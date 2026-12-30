import asyncio
import json
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, WebSocket, WebSocketDisconnect
from sqlalchemy.orm import Session

from apps.api.core.deps import authenticate_websocket, get_current_auth
from apps.api.core.errors import CedarError
from apps.api.db.session import app_sessions, get_db
from apps.api.enums.jobs import BackgroundJobStatus
from apps.api.schemas.jobs import BackgroundJobResponse
from apps.api.services.access import AuthenticatedContext, assert_workspace_member
from apps.api.services.jobs import get_workspace_job, list_workspace_jobs

router = APIRouter(prefix="/workspaces/{workspace_id}/jobs", tags=["jobs"])

_ACTIVE_STATUSES = {
    BackgroundJobStatus.AWAITING_DISPATCH,
    BackgroundJobStatus.QUEUED,
    BackgroundJobStatus.RUNNING,
    BackgroundJobStatus.RETRY_WAIT,
}


@router.get("", response_model=list[BackgroundJobResponse])
def get_jobs(
    workspace_id: UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
    subject_type: str | None = None,
    subject_id: str | None = None,
    status: BackgroundJobStatus | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[BackgroundJobResponse]:
    assert_workspace_member(db, auth.user.id, workspace_id)
    return list_workspace_jobs(
        db,
        workspace_id,
        subject_type=subject_type,
        subject_id=subject_id,
        status=status,
        limit=limit,
    )


@router.get("/{job_id}", response_model=BackgroundJobResponse)
def get_job_detail(
    workspace_id: UUID,
    job_id: UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> BackgroundJobResponse:
    assert_workspace_member(db, auth.user.id, workspace_id)
    return get_workspace_job(db, workspace_id, job_id)


def _jobs_fingerprint(jobs: list[BackgroundJobResponse]) -> str:
    return json.dumps(
        [
            (
                str(j.id),
                j.status.value,
                j.progress_percent,
                j.progress_message,
                j.updated_at.isoformat(),
                len(j.events),
            )
            for j in jobs
        ],
        separators=(",", ":"),
    )


@router.websocket("/ws")
async def workspace_jobs_ws(
    websocket: WebSocket,
    workspace_id: UUID,
    subject_type: str | None = Query(default=None),
    subject_id: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
) -> None:
    """Stream real-time workspace background jobs and unified timeline events over WebSocket."""
    sessions = app_sessions(websocket)
    session = sessions()
    try:
        auth = authenticate_websocket(websocket, session)
        assert_workspace_member(session, auth.user.id, workspace_id)
        initial_jobs = list_workspace_jobs(
            session,
            workspace_id,
            subject_type=subject_type,
            subject_id=subject_id,
            limit=limit,
        )
        user_id = auth.user.id
    except CedarError as exc:
        ws_code = 4401 if exc.status_code == 401 else (4403 if exc.status_code == 403 else 4404)
        await websocket.close(code=ws_code, reason=exc.code)
        return
    finally:
        session.close()

    await websocket.accept()
    try:
        await websocket.send_json(
            {
                "type": "jobs_snapshot",
                "jobs": [j.model_dump(mode="json") for j in initial_jobs],
            }
        )
        last_fp = _jobs_fingerprint(initial_jobs)
        has_active = any(j.status in _ACTIVE_STATUSES for j in initial_jobs)

        while True:
            # An idle timeline may never send a second snapshot. Observe the
            # disconnect even when nothing changed, without letting messages
            # from the client advance the polling schedule.
            try:
                async with asyncio.timeout(0.4 if has_active else 1.5):
                    while True:
                        if (await websocket.receive())["type"] == "websocket.disconnect":
                            return
            except TimeoutError:
                pass
            poll_session = sessions()
            try:
                assert_workspace_member(poll_session, user_id, workspace_id)
                jobs = list_workspace_jobs(
                    poll_session,
                    workspace_id,
                    subject_type=subject_type,
                    subject_id=subject_id,
                    limit=limit,
                )
            except CedarError:
                await websocket.close(code=4403)
                return
            finally:
                poll_session.close()

            has_active = any(j.status in _ACTIVE_STATUSES for j in jobs)
            fp = _jobs_fingerprint(jobs)
            if fp != last_fp:
                last_fp = fp
                await websocket.send_json(
                    {
                        "type": "jobs_snapshot",
                        "jobs": [j.model_dump(mode="json") for j in jobs],
                    }
                )
    except WebSocketDisconnect:
        return

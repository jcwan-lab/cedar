"""Real-time WebSocket stream and trigger endpoints for Argo evaluation pipelines."""

import asyncio
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, WebSocket, WebSocketDisconnect
from sqlalchemy.orm import Session

from apps.api.core.deps import authenticate_websocket, get_current_auth
from apps.api.core.errors import CedarError
from apps.api.db.session import get_db, get_session_factory
from apps.api.enums.access import ModuleKey
from apps.api.enums.evaluation import EvaluationRunStatus
from apps.api.schemas.evaluation import (
    ArgoNodeLogsResponse,
    ArgoPipelineSnapshotResponse,
    ArgoWorkflowYamlResponse,
    EvaluationRunResponse,
    RetryArgoNodeRequest,
)
from apps.api.services.access import AuthenticatedContext, assert_workspace_module_access
from apps.api.services.evaluation.pipeline import (
    build_pipeline_snapshot,
    get_node_logs,
    get_workflow_yaml,
    retry_evaluation_node,
    trigger_evaluation_run,
)
from apps.api.services.evaluation.reconcile import reconcile_evaluation_attempt, submit_evaluation_attempt

router = APIRouter(prefix="/workspaces/{workspace_id}/evaluations", tags=["evaluations"])


@router.post("/{run_id}/trigger", response_model=EvaluationRunResponse)
def post_trigger_run(
    workspace_id: UUID,
    run_id: UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> EvaluationRunResponse:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.EVALUATIONS)
    return trigger_evaluation_run(db, workspace_id=workspace_id, user_id=auth.user.id, run_id=run_id)


@router.get("/{run_id}/pipeline", response_model=ArgoPipelineSnapshotResponse)
def get_pipeline_snapshot(
    workspace_id: UUID,
    run_id: UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
    attempt_id: UUID | None = None,
) -> ArgoPipelineSnapshotResponse:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.EVALUATIONS)
    return build_pipeline_snapshot(
        db,
        workspace_id=workspace_id,
        user_id=auth.user.id,
        run_id=run_id,
        attempt_id=attempt_id,
    )


@router.get("/{run_id}/yaml", response_model=ArgoWorkflowYamlResponse)
def get_pipeline_yaml(
    workspace_id: UUID,
    run_id: UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
    attempt_id: UUID | None = None,
) -> ArgoWorkflowYamlResponse:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.EVALUATIONS)
    return get_workflow_yaml(
        db,
        workspace_id=workspace_id,
        user_id=auth.user.id,
        run_id=run_id,
        attempt_id=attempt_id,
    )


@router.get("/{run_id}/nodes/{node_name}/logs", response_model=ArgoNodeLogsResponse)
def get_pipeline_node_logs(
    workspace_id: UUID,
    run_id: UUID,
    node_name: str,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
    attempt_id: UUID | None = None,
) -> ArgoNodeLogsResponse:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.EVALUATIONS)
    return get_node_logs(
        db,
        workspace_id=workspace_id,
        user_id=auth.user.id,
        run_id=run_id,
        node_name=node_name,
        attempt_id=attempt_id,
    )


@router.post("/{run_id}/nodes/{node_name}/retry", response_model=ArgoPipelineSnapshotResponse)
def post_retry_pipeline_node(
    workspace_id: UUID,
    run_id: UUID,
    node_name: str,
    payload: RetryArgoNodeRequest,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> ArgoPipelineSnapshotResponse:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.EVALUATIONS)
    return retry_evaluation_node(
        db,
        workspace_id=workspace_id,
        actor_user_id=auth.user.id,
        run_id=run_id,
        node_name=node_name,
        restart_successful=payload.restart_successful,
        node_field_selector=payload.node_field_selector,
        parameters=payload.parameters,
    )


@router.websocket("/{run_id}/ws")
async def evaluation_pipeline_ws(
    websocket: WebSocket,
    workspace_id: UUID,
    run_id: UUID,
    attempt_id: UUID | None = Query(default=None),
    auto_trigger: bool = Query(default=False),
) -> None:
    """Stream real-time Argo DAG node statuses over WebSocket with A1 + A3 live folder authorization."""
    session = get_session_factory()()
    try:
        auth = authenticate_websocket(websocket, session)
        assert_workspace_module_access(session, auth.user.id, workspace_id, ModuleKey.EVALUATIONS)
        initial = build_pipeline_snapshot(
            session,
            workspace_id=workspace_id,
            user_id=auth.user.id,
            run_id=run_id,
            attempt_id=attempt_id,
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
        await websocket.send_json(initial.model_dump(mode="json"))

        if initial.is_terminal:
            complete_payload = initial.model_copy(update={"type": "pipeline_complete"})
            await websocket.send_json(complete_payload.model_dump(mode="json"))
            await websocket.close(code=1000)
            return

        # Optional action-button auto-trigger for queued attempts
        if auto_trigger and initial.status == EvaluationRunStatus.QUEUED:
            step_session = get_session_factory()()
            try:
                submit_evaluation_attempt(step_session, initial.attempt_id)
                after = build_pipeline_snapshot(
                    step_session,
                    workspace_id=workspace_id,
                    user_id=user_id,
                    run_id=run_id,
                    attempt_id=initial.attempt_id,
                )
            except CedarError:
                await websocket.send_json({"type": "access_revoked", "run_id": str(run_id)})
                await websocket.close(code=4404)
                return
            finally:
                step_session.close()

            # Emit progressive live node transitions so the DAG animates step-by-step as nodes complete
            if after.is_terminal and len(after.nodes) > 1:
                for step_idx in range(len(after.nodes)):
                    prog_nodes = []
                    for idx, node in enumerate(after.nodes):
                        if idx < step_idx:
                            prog_nodes.append(node)
                        elif idx == step_idx:
                            prog_nodes.append(node.model_copy(update={"phase": "Running"}))
                        else:
                            prog_nodes.append(node.model_copy(update={"phase": "Pending", "message": ""}))
                    frame = after.model_copy(
                        update={
                            "type": "pipeline_snapshot",
                            "status": EvaluationRunStatus.RUNNING,
                            "argo_phase": "Running",
                            "is_terminal": False,
                            "nodes": prog_nodes,
                        }
                    )
                    await websocket.send_json(frame.model_dump(mode="json"))
                    await asyncio.sleep(0.05)

            await websocket.send_json(after.model_dump(mode="json"))
            if after.is_terminal:
                await websocket.send_json(after.model_copy(update={"type": "pipeline_complete"}).model_dump(mode="json"))
                await websocket.close(code=1000)
                return

        # Live polling loop for active Argo Workflows (real cluster or held simulator)
        last_fingerprint = initial.model_dump_json()
        for _ in range(120):
            await asyncio.sleep(0.25)
            poll_session = get_session_factory()()
            try:
                reconcile_evaluation_attempt(poll_session, initial.attempt_id)
                snap = build_pipeline_snapshot(
                    poll_session,
                    workspace_id=workspace_id,
                    user_id=user_id,
                    run_id=run_id,
                    attempt_id=initial.attempt_id,
                )
            except CedarError:
                await websocket.send_json({"type": "access_revoked", "run_id": str(run_id)})
                await websocket.close(code=4404)
                return
            finally:
                poll_session.close()

            fp = snap.model_dump_json()
            if fp != last_fingerprint:
                last_fingerprint = fp
                await websocket.send_json(snap.model_dump(mode="json"))

            if snap.is_terminal:
                await websocket.send_json(snap.model_copy(update={"type": "pipeline_complete"}).model_dump(mode="json"))
                await websocket.close(code=1000)
                return
    except WebSocketDisconnect:
        return

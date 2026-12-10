from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from apps.api.core.deps import get_current_auth
from apps.api.db.session import get_db
from apps.api.enums.jobs import BackgroundJobStatus
from apps.api.schemas.jobs import BackgroundJobResponse
from apps.api.services.access import AuthenticatedContext, assert_workspace_member
from apps.api.services.jobs import get_workspace_job, list_workspace_jobs

router = APIRouter(prefix="/workspaces/{workspace_id}/jobs", tags=["jobs"])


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

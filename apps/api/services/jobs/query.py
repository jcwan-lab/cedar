from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from apps.api.core.errors import JobError
from apps.api.db.models.jobs import BackgroundJob
from apps.api.db.serialization import to_schema
from apps.api.enums.jobs import BackgroundJobStatus, JobErrorCode
from apps.api.schemas.jobs import BackgroundJobResponse
from apps.api.services.jobs.enqueue import workspace_scope_key


def list_workspace_jobs(
    db: Session,
    workspace_id: UUID,
    *,
    subject_type: str | None = None,
    subject_id: str | None = None,
    status: BackgroundJobStatus | None = None,
    limit: int = 50,
) -> list[BackgroundJobResponse]:
    stmt = select(BackgroundJob).where(BackgroundJob.scope_key == workspace_scope_key(workspace_id))
    if subject_type is not None:
        stmt = stmt.where(BackgroundJob.subject_type == subject_type)
    if subject_id is not None:
        stmt = stmt.where(BackgroundJob.subject_id == subject_id)
    if status is not None:
        stmt = stmt.where(BackgroundJob.status == status.value)

    rows = db.scalars(stmt.order_by(BackgroundJob.created_at.desc()).limit(limit)).all()
    return [to_schema(r, BackgroundJobResponse) for r in rows]


def get_workspace_job(db: Session, workspace_id: UUID, job_id: UUID) -> BackgroundJobResponse:
    job = db.scalar(
        select(BackgroundJob).where(
            BackgroundJob.id == job_id,
            BackgroundJob.scope_key == workspace_scope_key(workspace_id),
        )
    )
    if job is None:
        raise JobError(404, JobErrorCode.JOB_NOT_FOUND, "Background job not found")
    return to_schema(job, BackgroundJobResponse)

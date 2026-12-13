from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from apps.api.core.errors import JobError
from apps.api.db.models.access import User
from apps.api.db.models.jobs import BackgroundJob, BackgroundJobEvent
from apps.api.db.serialization import to_schema
from apps.api.enums.jobs import BackgroundJobStatus, JobErrorCode
from apps.api.schemas.jobs import BackgroundJobEventResponse, BackgroundJobResponse
from apps.api.services.jobs.enqueue import workspace_scope_key


def _hydrate_jobs(db: Session, rows: list[BackgroundJob]) -> list[BackgroundJobResponse]:
    if not rows:
        return []
    job_ids = [r.id for r in rows]
    actor_ids = {r.actor_user_id for r in rows if r.actor_user_id is not None}

    user_map: dict[UUID, str] = {}
    if actor_ids:
        for u in db.scalars(select(User).where(User.id.in_(actor_ids))).all():
            user_map[u.id] = u.username

    events_by_job: dict[UUID, list[BackgroundJobEventResponse]] = {jid: [] for jid in job_ids}
    event_rows = list(
        db.scalars(
            select(BackgroundJobEvent)
            .where(BackgroundJobEvent.job_id.in_(job_ids))
            .order_by(BackgroundJobEvent.seq.asc(), BackgroundJobEvent.created_at.asc())
        ).all()
    )
    for ev in event_rows:
        events_by_job[ev.job_id].append(to_schema(ev, BackgroundJobEventResponse))

    out: list[BackgroundJobResponse] = []
    for r in rows:
        dto = to_schema(r, BackgroundJobResponse)
        dto.actor_username = user_map.get(r.actor_user_id) if r.actor_user_id else None
        dto.events = events_by_job.get(r.id, [])
        out.append(dto)
    return out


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

    rows = list(db.scalars(stmt.order_by(BackgroundJob.created_at.desc()).limit(limit)).all())
    return _hydrate_jobs(db, rows)


def get_workspace_job(db: Session, workspace_id: UUID, job_id: UUID) -> BackgroundJobResponse:
    job = db.scalar(
        select(BackgroundJob).where(
            BackgroundJob.id == job_id,
            BackgroundJob.scope_key == workspace_scope_key(workspace_id),
        )
    )
    if job is None:
        raise JobError(404, JobErrorCode.JOB_NOT_FOUND, "Background job not found")
    return _hydrate_jobs(db, [job])[0]

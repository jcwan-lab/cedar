from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from apps.api.db.models.jobs import BackgroundJob, OutboxEvent
from apps.api.db.serialization import to_schema
from apps.api.enums.jobs import BackgroundJobStatus, OutboxStatus
from apps.api.schemas.jobs import BackgroundJobResponse


def workspace_scope_key(workspace_id: UUID) -> str:
    return f"workspace:{workspace_id}"


def enqueue_job(
    db: Session,
    *,
    scope_key: str,
    task_name: str,
    idempotency_key: str,
    subject_type: str,
    subject_id: str,
    actor_user_id: UUID | None = None,
    payload: dict[str, Any] | None = None,
    max_attempts: int = 3,
    available_at: datetime | None = None,
    commit: bool = True,
) -> tuple[BackgroundJobResponse, bool]:
    """Create a background job + outbox event atomically; idempotent on (scope_key, task_name, idempotency_key).

    Returns (job_response, created). Set commit=False when embedding inside a larger business transaction.
    """
    existing = db.scalar(
        select(BackgroundJob).where(
            BackgroundJob.scope_key == scope_key,
            BackgroundJob.task_name == task_name,
            BackgroundJob.idempotency_key == idempotency_key,
        )
    )
    if existing is not None:
        return to_schema(existing, BackgroundJobResponse), False

    now = available_at or datetime.now(timezone.utc)
    job = BackgroundJob(
        scope_key=scope_key,
        task_name=task_name,
        idempotency_key=idempotency_key,
        subject_type=subject_type,
        subject_id=subject_id,
        actor_user_id=actor_user_id,
        payload=payload or {},
        status=BackgroundJobStatus.AWAITING_DISPATCH.value,
        max_attempts=max_attempts,
    )
    nested = db.begin_nested()
    try:
        db.add(job)
        db.flush()
        db.add(
            OutboxEvent(
                job_id=job.id,
                task_name=task_name,
                status=OutboxStatus.PENDING.value,
                available_at=now,
            )
        )
        nested.commit()
    except IntegrityError:
        nested.rollback()
        existing = db.scalar(
            select(BackgroundJob).where(
                BackgroundJob.scope_key == scope_key,
                BackgroundJob.task_name == task_name,
                BackgroundJob.idempotency_key == idempotency_key,
            )
        )
        if existing is None:
            raise
        return to_schema(existing, BackgroundJobResponse), False

    if commit:
        db.commit()
    return to_schema(job, BackgroundJobResponse), True

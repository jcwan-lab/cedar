from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from apps.api.db.models.jobs import BackgroundJob, BackgroundJobEvent, OutboxEvent
from apps.api.db.serialization import to_schema
from apps.api.enums.jobs import BackgroundJobStatus, JobEventLevel, OutboxStatus
from apps.api.schemas.jobs import BackgroundJobEventResponse, BackgroundJobResponse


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
    title: str = "",
    payload: dict[str, Any] | None = None,
    max_attempts: int = 3,
    available_at: datetime | None = None,
    commit: bool = True,
) -> tuple[BackgroundJobResponse, bool]:
    """Create a background job + outbox event + initial timeline event atomically.

    Idempotent on (scope_key, task_name, idempotency_key).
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
    resolved_title = title.strip() or task_name
    job = BackgroundJob(
        scope_key=scope_key,
        task_name=task_name,
        idempotency_key=idempotency_key,
        subject_type=subject_type,
        subject_id=subject_id,
        actor_user_id=actor_user_id,
        title=resolved_title[:256],
        payload=payload or {},
        status=BackgroundJobStatus.AWAITING_DISPATCH.value,
        progress_percent=0,
        progress_message="Queued for background execution",
        result_summary={},
        max_attempts=max_attempts,
    )
    initial_event: BackgroundJobEvent | None = None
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
        initial_event = BackgroundJobEvent(
            job_id=job.id,
            seq=1,
            level=JobEventLevel.INFO.value,
            stage="queued",
            message=f"Task queued: {resolved_title}",
            progress_percent=0,
            details={"task_name": task_name, "subject_type": subject_type, "subject_id": subject_id},
            created_at=now,
        )
        db.add(initial_event)
        db.flush()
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
    dto = to_schema(job, BackgroundJobResponse)
    if initial_event is not None:
        dto.events = [to_schema(initial_event, BackgroundJobEventResponse)]
    return dto, True

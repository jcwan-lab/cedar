from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from apps.api.core.errors import JobError
from apps.api.db.models.jobs import BackgroundJob, OutboxEvent
from apps.api.db.serialization import to_schema
from apps.api.enums.jobs import BackgroundJobStatus, JobErrorCode, OutboxStatus
from apps.api.schemas.jobs import BackgroundJobResponse, OutboxEventResponse

DEFAULT_LEASE_SECONDS = 300


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def fetch_due_outbox_events(
    db: Session,
    *,
    limit: int = 50,
    now: datetime | None = None,
) -> list[OutboxEventResponse]:
    current = now or _utcnow()
    rows = db.scalars(
        select(OutboxEvent)
        .where(OutboxEvent.status == OutboxStatus.PENDING.value, OutboxEvent.available_at <= current)
        .order_by(OutboxEvent.available_at.asc(), OutboxEvent.created_at.asc())
        .limit(limit)
    ).all()
    return [to_schema(r, OutboxEventResponse) for r in rows]


def mark_outbox_dispatched(
    db: Session,
    outbox_id: UUID,
    broker_message_id: str,
    *,
    now: datetime | None = None,
) -> BackgroundJobResponse:
    """Mark outbox dispatched and advance job awaiting_dispatch -> queued without overwriting running/terminal."""
    current = now or _utcnow()
    event = db.get(OutboxEvent, outbox_id)
    if event is None:
        raise JobError(404, JobErrorCode.JOB_NOT_FOUND, "Outbox event not found")

    event.status = OutboxStatus.DISPATCHED.value
    event.dispatched_at = current
    event.broker_message_id = broker_message_id

    db.execute(
        update(BackgroundJob)
        .where(
            BackgroundJob.id == event.job_id,
            BackgroundJob.status == BackgroundJobStatus.AWAITING_DISPATCH.value,
        )
        .values(
            status=BackgroundJobStatus.QUEUED.value,
            last_message_id=broker_message_id,
            updated_at=current,
        )
    )
    db.commit()
    job = db.get(BackgroundJob, event.job_id)
    if job is None:
        raise JobError(404, JobErrorCode.JOB_NOT_FOUND, "Background job not found")
    return to_schema(job, BackgroundJobResponse)


def claim_job(
    db: Session,
    job_id: UUID,
    *,
    message_id: str | None = None,
    lease_seconds: int = DEFAULT_LEASE_SECONDS,
    now: datetime | None = None,
) -> BackgroundJobResponse | None:
    """Atomically claim a claimable job, incrementing attempt_count and setting lease_until."""
    current = now or _utcnow()
    claimable = (
        BackgroundJobStatus.AWAITING_DISPATCH.value,
        BackgroundJobStatus.QUEUED.value,
        BackgroundJobStatus.RETRY_WAIT.value,
    )
    job = db.scalar(
        select(BackgroundJob)
        .where(BackgroundJob.id == job_id)
        .with_for_update()
    )
    if job is None:
        raise JobError(404, JobErrorCode.JOB_NOT_FOUND, "Background job not found")
    if job.status not in claimable:
        db.rollback()
        return None
    if job.status == BackgroundJobStatus.RETRY_WAIT.value and job.next_retry_at and job.next_retry_at > current:
        db.rollback()
        return None

    job.status = BackgroundJobStatus.RUNNING.value
    job.attempt_count += 1
    job.lease_until = current + timedelta(seconds=lease_seconds)
    job.next_retry_at = None
    if job.started_at is None:
        job.started_at = current
    if message_id is not None:
        job.last_message_id = message_id
    job.updated_at = current
    db.commit()
    return to_schema(job, BackgroundJobResponse)


def complete_job(
    db: Session,
    job_id: UUID,
    *,
    expected_attempt: int,
    now: datetime | None = None,
) -> BackgroundJobResponse:
    """Mark job succeeded only if expected_attempt matches current attempt_count."""
    current = now or _utcnow()
    job = db.scalar(select(BackgroundJob).where(BackgroundJob.id == job_id).with_for_update())
    if job is None:
        raise JobError(404, JobErrorCode.JOB_NOT_FOUND, "Background job not found")
    if job.status != BackgroundJobStatus.RUNNING.value or job.attempt_count != expected_attempt:
        db.rollback()
        raise JobError(409, JobErrorCode.STALE_ATTEMPT, "Attempt number does not match active running job")

    job.status = BackgroundJobStatus.SUCCEEDED.value
    job.lease_until = None
    job.finished_at = current
    job.last_error_code = None
    job.last_error_summary = None
    job.updated_at = current
    db.commit()
    return to_schema(job, BackgroundJobResponse)


def fail_or_retry_job(
    db: Session,
    job_id: UUID,
    *,
    expected_attempt: int,
    error_code: str,
    error_summary: str,
    retryable: bool = True,
    retry_delay_seconds: int = 30,
    now: datetime | None = None,
) -> BackgroundJobResponse:
    """Transition a running job to retry_wait (with new outbox event) or terminal failed."""
    current = now or _utcnow()
    job = db.scalar(select(BackgroundJob).where(BackgroundJob.id == job_id).with_for_update())
    if job is None:
        raise JobError(404, JobErrorCode.JOB_NOT_FOUND, "Background job not found")
    if job.status != BackgroundJobStatus.RUNNING.value or job.attempt_count != expected_attempt:
        db.rollback()
        raise JobError(409, JobErrorCode.STALE_ATTEMPT, "Attempt number does not match active running job")

    job.lease_until = None
    job.last_error_code = error_code[:128]
    job.last_error_summary = error_summary[:1000]
    job.updated_at = current

    if retryable and job.attempt_count < job.max_attempts:
        retry_at = current + timedelta(seconds=retry_delay_seconds)
        job.status = BackgroundJobStatus.RETRY_WAIT.value
        job.next_retry_at = retry_at
        db.add(
            OutboxEvent(
                job_id=job.id,
                task_name=job.task_name,
                status=OutboxStatus.PENDING.value,
                available_at=retry_at,
            )
        )
    else:
        job.status = BackgroundJobStatus.FAILED.value
        job.next_retry_at = None
        job.finished_at = current

    db.commit()
    return to_schema(job, BackgroundJobResponse)


def reconcile_expired_leases(
    db: Session,
    *,
    retry_delay_seconds: int = 10,
    now: datetime | None = None,
) -> list[BackgroundJobResponse]:
    """Recover running jobs whose worker lease has expired."""
    current = now or _utcnow()
    expired = list(
        db.scalars(
            select(BackgroundJob)
            .where(
                BackgroundJob.status == BackgroundJobStatus.RUNNING.value,
                BackgroundJob.lease_until.is_not(None),
                BackgroundJob.lease_until <= current,
            )
            .with_for_update(skip_locked=True)
        ).all()
    )
    recovered: list[BackgroundJobResponse] = []
    for job in expired:
        job.lease_until = None
        job.last_error_code = "jobs.lease_expired"
        job.last_error_summary = "Worker lease expired before completion"
        job.updated_at = current
        if job.attempt_count < job.max_attempts:
            retry_at = current + timedelta(seconds=retry_delay_seconds)
            job.status = BackgroundJobStatus.RETRY_WAIT.value
            job.next_retry_at = retry_at
            db.add(
                OutboxEvent(
                    job_id=job.id,
                    task_name=job.task_name,
                    status=OutboxStatus.PENDING.value,
                    available_at=retry_at,
                )
            )
        else:
            job.status = BackgroundJobStatus.FAILED.value
            job.finished_at = current
        recovered.append(to_schema(job, BackgroundJobResponse))
    db.commit()
    return recovered

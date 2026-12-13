from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from apps.api.core.errors import JobError
from apps.api.db.models.jobs import BackgroundJob, BackgroundJobEvent, OutboxEvent
from apps.api.db.serialization import to_schema
from apps.api.enums.jobs import BackgroundJobStatus, JobErrorCode, JobEventLevel, OutboxStatus
from apps.api.schemas.jobs import (
    BackgroundJobEventResponse,
    BackgroundJobResponse,
    OutboxEventResponse,
)

DEFAULT_LEASE_SECONDS = 300


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _next_event_seq(db: Session, job_id: UUID) -> int:
    current_max = db.scalar(
        select(func.max(BackgroundJobEvent.seq)).where(BackgroundJobEvent.job_id == job_id)
    )
    return int(current_max or 0) + 1


def append_job_event(
    db: Session,
    job_id: UUID,
    *,
    level: JobEventLevel,
    stage: str,
    message: str,
    progress_percent: int | None = None,
    details: dict[str, Any] | None = None,
    now: datetime | None = None,
    commit: bool = False,
) -> BackgroundJobEventResponse:
    """Append a structured timeline event for a background job."""
    current = now or _utcnow()
    ev = BackgroundJobEvent(
        job_id=job_id,
        seq=_next_event_seq(db, job_id),
        level=level.value,
        stage=stage[:64],
        message=message[:2000],
        progress_percent=progress_percent,
        details=dict(details or {}),
        created_at=current,
    )
    db.add(ev)
    db.flush()
    if commit:
        db.commit()
    return to_schema(ev, BackgroundJobEventResponse)


def report_job_progress(
    db: Session,
    job_id: UUID,
    *,
    progress_percent: int,
    stage: str,
    message: str,
    level: JobEventLevel = JobEventLevel.PROGRESS,
    details: dict[str, Any] | None = None,
    now: datetime | None = None,
) -> BackgroundJobResponse:
    """Update real-time job progress percentage/message and emit a timeline event."""
    current = now or _utcnow()
    clamped = max(0, min(100, int(progress_percent)))
    job = db.get(BackgroundJob, job_id)
    if job is None:
        raise JobError(404, JobErrorCode.JOB_NOT_FOUND, "Background job not found")
    job.progress_percent = clamped
    job.progress_message = message[:2000]
    job.updated_at = current
    append_job_event(
        db,
        job.id,
        level=level,
        stage=stage,
        message=message,
        progress_percent=clamped,
        details=details,
        now=current,
        commit=False,
    )
    db.commit()
    return to_schema(job, BackgroundJobResponse)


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

    res = db.execute(
        update(BackgroundJob)
        .where(
            BackgroundJob.id == event.job_id,
            BackgroundJob.status == BackgroundJobStatus.AWAITING_DISPATCH.value,
        )
        .values(
            status=BackgroundJobStatus.QUEUED.value,
            last_message_id=broker_message_id,
            progress_message="Dispatched to worker queue",
            updated_at=current,
        )
    )
    if getattr(res, "rowcount", 0) > 0:
        append_job_event(
            db,
            event.job_id,
            level=JobEventLevel.INFO,
            stage="dispatched",
            message="Dispatched to background worker queue",
            progress_percent=0,
            details={"broker_message_id": broker_message_id},
            now=current,
            commit=False,
        )
    db.commit()
    job = db.get(BackgroundJob, event.job_id)
    if job is None:
        raise JobError(404, JobErrorCode.JOB_NOT_FOUND, "Background job not found")
    return to_schema(job, BackgroundJobResponse)


def mark_job_outbox_dispatched_locally(
    db: Session,
    job_id: UUID,
    *,
    message_id: str = "local-bg",
    now: datetime | None = None,
) -> None:
    """Mark pending outbox events for a locally executed job as dispatched."""
    current = now or _utcnow()
    db.execute(
        update(OutboxEvent)
        .where(OutboxEvent.job_id == job_id, OutboxEvent.status == OutboxStatus.PENDING.value)
        .values(
            status=OutboxStatus.DISPATCHED.value,
            dispatched_at=current,
            broker_message_id=message_id,
        )
    )
    db.commit()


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
    job.progress_percent = max(job.progress_percent, 5)
    job.progress_message = f"Running (attempt {job.attempt_count}/{job.max_attempts})"
    if job.started_at is None:
        job.started_at = current
    if message_id is not None:
        job.last_message_id = message_id
    job.updated_at = current
    append_job_event(
        db,
        job.id,
        level=JobEventLevel.INFO,
        stage="started",
        message=f"Worker started execution (attempt {job.attempt_count}/{job.max_attempts})",
        progress_percent=job.progress_percent,
        details={"attempt": job.attempt_count, "max_attempts": job.max_attempts},
        now=current,
        commit=False,
    )
    db.commit()
    return to_schema(job, BackgroundJobResponse)


def complete_job(
    db: Session,
    job_id: UUID,
    *,
    expected_attempt: int,
    result_summary: dict[str, Any] | None = None,
    completion_message: str | None = None,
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

    summary_msg = completion_message or "Completed successfully"
    job.status = BackgroundJobStatus.SUCCEEDED.value
    job.progress_percent = 100
    job.progress_message = summary_msg[:2000]
    if result_summary is not None:
        job.result_summary = dict(result_summary)
    job.lease_until = None
    job.finished_at = current
    job.last_error_code = None
    job.last_error_summary = None
    job.updated_at = current
    append_job_event(
        db,
        job.id,
        level=JobEventLevel.SUCCESS,
        stage="completed",
        message=summary_msg,
        progress_percent=100,
        details=dict(result_summary or {}),
        now=current,
        commit=False,
    )
    db.commit()
    return to_schema(job, BackgroundJobResponse)


def fail_or_retry_job(
    db: Session,
    job_id: UUID,
    *,
    expected_attempt: int,
    error_code: str,
    error_summary: str,
    error_details: dict[str, Any] | None = None,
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

    details_payload = {
        "error_code": error_code[:128],
        "attempt": job.attempt_count,
        "max_attempts": job.max_attempts,
        **(error_details or {}),
    }

    if retryable and job.attempt_count < job.max_attempts:
        retry_at = current + timedelta(seconds=retry_delay_seconds)
        job.status = BackgroundJobStatus.RETRY_WAIT.value
        job.next_retry_at = retry_at
        job.progress_message = f"Retry scheduled in {retry_delay_seconds}s: {error_summary[:300]}"
        db.add(
            OutboxEvent(
                job_id=job.id,
                task_name=job.task_name,
                status=OutboxStatus.PENDING.value,
                available_at=retry_at,
            )
        )
        append_job_event(
            db,
            job.id,
            level=JobEventLevel.WARNING,
            stage="retrying",
            message=f"Attempt {job.attempt_count} failed ({error_code}): {error_summary}. Retrying in {retry_delay_seconds}s.",
            progress_percent=job.progress_percent,
            details=details_payload,
            now=current,
            commit=False,
        )
    else:
        job.status = BackgroundJobStatus.FAILED.value
        job.next_retry_at = None
        job.finished_at = current
        job.progress_message = f"Failed: {error_summary[:300]}"
        append_job_event(
            db,
            job.id,
            level=JobEventLevel.ERROR,
            stage="failed",
            message=f"Task failed ({error_code}): {error_summary}",
            progress_percent=job.progress_percent,
            details=details_payload,
            now=current,
            commit=False,
        )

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
            job.progress_message = "Worker lease expired; retry scheduled"
            db.add(
                OutboxEvent(
                    job_id=job.id,
                    task_name=job.task_name,
                    status=OutboxStatus.PENDING.value,
                    available_at=retry_at,
                )
            )
            append_job_event(
                db,
                job.id,
                level=JobEventLevel.WARNING,
                stage="lease_expired",
                message="Worker lease expired before completion; scheduled retry",
                progress_percent=job.progress_percent,
                details={"error_code": "jobs.lease_expired"},
                now=current,
                commit=False,
            )
        else:
            job.status = BackgroundJobStatus.FAILED.value
            job.finished_at = current
            job.progress_message = "Failed: worker lease expired"
            append_job_event(
                db,
                job.id,
                level=JobEventLevel.ERROR,
                stage="failed",
                message="Worker lease expired and max attempts reached",
                progress_percent=job.progress_percent,
                details={"error_code": "jobs.lease_expired"},
                now=current,
                commit=False,
            )
        recovered.append(to_schema(job, BackgroundJobResponse))
    db.commit()
    return recovered

"""Controllable-clock active work time tracking and reporting (W6)."""

from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from apps.api.core.errors import WorkflowError
from apps.api.db.models.templates import Batch
from apps.api.db.models.workflow import ActiveTimeInterval, BatchStep, StepAttempt
from apps.api.enums.workflow import ActivitySignalType, WorkflowErrorCode
from apps.api.schemas.workflow import ActiveTimeSummaryResponse, ReportActivityResponse
from apps.api.services.workflow.execution import assert_active_lease_holder

MAX_REPORT_PERIOD_SECONDS = 30
ACTIVE_INTERACTIVE_SIGNALS = {
    ActivitySignalType.EDIT,
    ActivitySignalType.LABEL_SELECT,
    ActivitySignalType.TIMELINE_SCRUB,
    ActivitySignalType.READING_CONFIRM,
}


def _utcnow(now: datetime | None = None) -> datetime:
    return now or datetime.now(timezone.utc)


def report_active_time(
    db: Session,
    *,
    workspace_id: UUID,
    attempt_id: UUID,
    user_id: UUID,
    lease_generation: int,
    event_seq: int,
    activity_type: ActivitySignalType,
    duration_seconds: int,
    active_audio_progress: bool = False,
    now: datetime | None = None,
) -> ReportActivityResponse:
    """Validate active signal, enforce inactivity threshold & double-tab dedup, and optionally renew lease."""
    current = _utcnow(now)
    attempt = db.scalar(
        select(StepAttempt)
        .where(StepAttempt.id == attempt_id, StepAttempt.workspace_id == workspace_id)
        .with_for_update()
    )
    if attempt is None:
        raise WorkflowError(404, WorkflowErrorCode.ATTEMPT_NOT_FOUND, "Step attempt not found")

    batch = db.get(Batch, attempt.batch_id)
    step = db.get(BatchStep, attempt.step_id)
    if batch is None or step is None:
        raise WorkflowError(404, WorkflowErrorCode.STEP_NOT_FOUND, "Batch step not found")

    assert_active_lease_holder(db, attempt, batch, step, user_id, lease_generation, current)

    # Deduplicate by (attempt_id, user_id, lease_generation, event_seq)
    existing = db.scalar(
        select(ActiveTimeInterval).where(
            ActiveTimeInterval.attempt_id == attempt.id,
            ActiveTimeInterval.user_id == user_id,
            ActiveTimeInterval.lease_generation == lease_generation,
            ActiveTimeInterval.event_seq == event_seq,
        )
    )
    if existing is not None:
        return ReportActivityResponse(
            recorded=False,
            counted_seconds=existing.duration_seconds,
            lease_renewed=False,
            lease_expires_at=attempt.lease_expires_at,
        )

    # Pure heartbeat never counts time and never renews lease
    if activity_type == ActivitySignalType.HEARTBEAT:
        return ReportActivityResponse(
            recorded=False,
            counted_seconds=0,
            lease_renewed=False,
            lease_expires_at=attempt.lease_expires_at,
        )

    # Audio playback requires active playback progress AND must respect inactivity threshold
    if activity_type == ActivitySignalType.AUDIO_PLAYBACK:
        if not active_audio_progress:
            return ReportActivityResponse(
                recorded=False,
                counted_seconds=0,
                lease_renewed=False,
                lease_expires_at=attempt.lease_expires_at,
            )
        last_interactive = db.scalar(
            select(ActiveTimeInterval.ended_at)
            .where(
                ActiveTimeInterval.attempt_id == attempt.id,
                ActiveTimeInterval.user_id == user_id,
                ActiveTimeInterval.lease_generation == lease_generation,
                ActiveTimeInterval.activity_type.in_([s.value for s in ACTIVE_INTERACTIVE_SIGNALS]),
            )
            .order_by(ActiveTimeInterval.ended_at.desc())
            .limit(1)
        )
        baseline = last_interactive or attempt.started_at or current
        if (current - baseline).total_seconds() > step.inactivity_threshold_seconds:
            return ReportActivityResponse(
                recorded=False,
                counted_seconds=0,
                lease_renewed=False,
                lease_expires_at=attempt.lease_expires_at,
                needs_reading_confirm=True,
            )

    # Cap to single reporting period and prevent double-counting overlapping windows for same user
    clamped = min(max(duration_seconds, 0), MAX_REPORT_PERIOD_SECONDS)
    if clamped == 0:
        return ReportActivityResponse(
            recorded=False,
            counted_seconds=0,
            lease_renewed=False,
            lease_expires_at=attempt.lease_expires_at,
        )

    proposed_start = current - timedelta(seconds=clamped)
    latest_user_end = db.scalar(
        select(ActiveTimeInterval.ended_at)
        .where(
            ActiveTimeInterval.user_id == user_id,
            ActiveTimeInterval.ended_at > proposed_start,
        )
        .order_by(ActiveTimeInterval.ended_at.desc())
        .limit(1)
    )
    effective_start = max(proposed_start, latest_user_end) if latest_user_end is not None else proposed_start
    counted = max(0, int((current - effective_start).total_seconds()))

    if counted == 0:
        return ReportActivityResponse(
            recorded=False,
            counted_seconds=0,
            lease_renewed=False,
            lease_expires_at=attempt.lease_expires_at,
        )

    db.add(
        ActiveTimeInterval(
            workspace_id=workspace_id,
            project_id=batch.project_id,
            attempt_id=attempt.id,
            user_id=user_id,
            lease_generation=lease_generation,
            event_seq=event_seq,
            activity_type=activity_type.value,
            started_at=effective_start,
            ended_at=current,
            duration_seconds=counted,
        )
    )
    attempt.lease_expires_at = current + timedelta(seconds=step.lease_seconds)
    attempt.updated_at = current
    db.commit()

    return ReportActivityResponse(
        recorded=True,
        counted_seconds=counted,
        lease_renewed=True,
        lease_expires_at=attempt.lease_expires_at,
    )


def get_attempt_active_time(db: Session, workspace_id: UUID, attempt_id: UUID) -> ActiveTimeSummaryResponse:
    attempt = db.scalar(
        select(StepAttempt).where(StepAttempt.id == attempt_id, StepAttempt.workspace_id == workspace_id)
    )
    if attempt is None:
        raise WorkflowError(404, WorkflowErrorCode.ATTEMPT_NOT_FOUND, "Step attempt not found")

    rows = db.scalars(
        select(ActiveTimeInterval).where(ActiveTimeInterval.attempt_id == attempt.id)
    ).all()
    totals: dict[str, int] = {}
    for row in rows:
        uid = str(row.user_id)
        totals[uid] = totals.get(uid, 0) + row.duration_seconds
    return ActiveTimeSummaryResponse(
        attempt_id=attempt.id,
        totals_by_user=totals,
        total_seconds=sum(totals.values()),
    )

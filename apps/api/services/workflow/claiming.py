"""Concurrent claiming, batch reservations, assignment, skip, and cancellation (W1, W2, W4, W5)."""

from datetime import datetime, timedelta, timezone
import hashlib
import json
from uuid import UUID

from sqlalchemy import func, or_, select, text
from sqlalchemy.orm import Session

from apps.api.core.errors import WorkflowError
from apps.api.db.models.access import WorkspaceMember
from apps.api.db.models.templates import Batch
from apps.api.db.models.workflow import (
    AnnotationRevision,
    BatchStep,
    SourceItem,
    StepAttempt,
    StepReservation,
    WorkItem,
    WorkItemSkip,
    WorkflowIdempotency,
)
from apps.api.enums.workflow import (
    ClaimMode,
    StepAttemptStatus,
    StepKind,
    WorkItemLifecycle,
    WorkflowErrorCode,
)
from apps.api.schemas.workflow import ClaimNextResponse, StepAttemptResponse
from apps.api.services.groups import get_eligible_user_ids_for_step
from apps.api.services.workflow.setup import build_attempt_response


def _utcnow(now: datetime | None = None) -> datetime:
    return now or datetime.now(timezone.utc)


def _request_digest(payload: dict[str, object]) -> str:
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
    ).hexdigest()


def _lock_user_claim_slot(db: Session, user_id: UUID, batch_id: UUID, step_id: UUID) -> None:
    """Serialize claims for the same (user, batch, step) inside PostgreSQL transaction."""
    slot_key = hashlib.sha256(f"{user_id}:{batch_id}:{step_id}".encode("utf-8")).digest()
    lock_int = int.from_bytes(slot_key[:8], "big", signed=True)
    db.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": lock_int})


def reclaim_expired_for_step(db: Session, batch_id: UUID, step_id: UUID, now: datetime) -> None:
    """Reclaim expired edit leases (preserving drafts, bumping generation) and expired reservations."""
    expired_attempts = list(
        db.scalars(
            select(StepAttempt)
            .where(
                StepAttempt.batch_id == batch_id,
                StepAttempt.step_id == step_id,
                StepAttempt.status == StepAttemptStatus.IN_PROGRESS.value,
                StepAttempt.lease_expires_at.is_not(None),
                StepAttempt.lease_expires_at <= now,
            )
            .with_for_update(skip_locked=True)
        ).all()
    )
    for attempt in expired_attempts:
        attempt.status = StepAttemptStatus.READY.value
        attempt.lease_holder_id = None
        attempt.lease_expires_at = None
        attempt.lease_generation += 1
        attempt.updated_at = now

    expired_reservations = list(
        db.scalars(
            select(StepReservation)
            .join(StepAttempt, StepAttempt.id == StepReservation.attempt_id)
            .where(
                StepAttempt.batch_id == batch_id,
                StepAttempt.step_id == step_id,
                StepReservation.released_at.is_(None),
                StepReservation.expires_at <= now,
            )
            .with_for_update(skip_locked=True)
        ).all()
    )
    for res in expired_reservations:
        res.released_at = now
    db.flush()


def _is_attempt_blocked_for_user(
    db: Session,
    attempt: StepAttempt,
    step: BatchStep,
    user_id: UUID,
    now: datetime,
) -> bool:
    if attempt.designated_user_id is not None and attempt.designated_user_id != user_id:
        return True

    # Self-review / self-acceptance guard
    if (
        step.kind in (StepKind.REVIEW.value, StepKind.ACCEPTANCE.value)
        and not step.allow_self_review
        and attempt.input_revision_id
    ):
        rev = db.get(AnnotationRevision, attempt.input_revision_id)
        if rev is not None and rev.author_id == user_id:
            return True

    # Active reservation by anyone
    active_res = db.scalar(
        select(StepReservation.id).where(
            StepReservation.attempt_id == attempt.id,
            StepReservation.released_at.is_(None),
            StepReservation.expires_at > now,
        )
    )
    if active_res is not None:
        return True

    # Active skip cooldown for this user
    active_skip = db.scalar(
        select(WorkItemSkip.id).where(
            WorkItemSkip.work_item_id == attempt.work_item_id,
            WorkItemSkip.step_id == step.id,
            WorkItemSkip.user_id == user_id,
            WorkItemSkip.cooldown_until > now,
        )
    )
    return active_skip is not None


def claim_next(
    db: Session,
    *,
    workspace_id: UUID,
    batch_id: UUID,
    step_id: UUID,
    user_id: UUID,
    idempotency_key: str,
    count: int = 1,
    now: datetime | None = None,
) -> ClaimNextResponse | None:
    current = _utcnow(now)
    batch = db.scalar(select(Batch).where(Batch.id == batch_id, Batch.workspace_id == workspace_id))
    if batch is None:
        raise WorkflowError(404, WorkflowErrorCode.BATCH_NOT_FOUND, "Batch not found")

    # Membership removal and step edits take exclusive locks in this same order.
    member = db.scalar(
        select(WorkspaceMember.id).where(
            WorkspaceMember.workspace_id == workspace_id, WorkspaceMember.user_id == user_id,
        ).with_for_update(read=True)
    )
    if member is None:
        raise WorkflowError(403, WorkflowErrorCode.NOT_ELIGIBLE, "User is not eligible for this step")
    step = db.scalar(
        select(BatchStep).where(BatchStep.id == step_id, BatchStep.batch_id == batch.id)
        .with_for_update(read=True)
    )
    if step is None:
        raise WorkflowError(404, WorkflowErrorCode.STEP_NOT_FOUND, "Batch step not found")

    eligible = get_eligible_user_ids_for_step(db, workspace_id, step)
    if user_id not in eligible:
        raise WorkflowError(403, WorkflowErrorCode.NOT_ELIGIBLE, "User is not eligible for this step")

    _lock_user_claim_slot(db, user_id, batch.id, step.id)

    # Check idempotency record first
    scope_key = f"claim:{batch.id}:{step.id}"
    req_digest = _request_digest({"step_id": str(step.id), "count": count})
    idem = db.scalar(
        select(WorkflowIdempotency).where(
            WorkflowIdempotency.scope_key == scope_key,
            WorkflowIdempotency.user_id == user_id,
            WorkflowIdempotency.idempotency_key == idempotency_key,
        )
    )
    if idem is not None:
        if idem.request_digest != req_digest:
            raise WorkflowError(
                409,
                WorkflowErrorCode.IDEMPOTENCY_CONFLICT,
                "Idempotency key reused with different claim parameters",
            )
        attempt_ids = [UUID(aid) for aid in idem.response_payload.get("attempt_ids", [])]
        if not attempt_ids:
            return None
        attempts: list[StepAttemptResponse] = []
        for aid in attempt_ids:
            row = db.get(StepAttempt, aid)
            if row is not None:
                res_row = db.scalar(
                    select(StepReservation).where(
                        StepReservation.attempt_id == row.id,
                        StepReservation.user_id == user_id,
                        StepReservation.released_at.is_(None),
                    )
                )
                attempts.append(build_attempt_response(db, row, reservation=res_row))
        return ClaimNextResponse(mode=ClaimMode(step.claim_mode), attempts=attempts)

    reclaim_expired_for_step(db, batch.id, step.id, current)

    # Single claim mode: return existing active lease if present
    if step.claim_mode == ClaimMode.SINGLE.value:
        existing_lease = db.scalar(
            select(StepAttempt)
            .where(
                StepAttempt.batch_id == batch.id,
                StepAttempt.step_id == step.id,
                StepAttempt.status == StepAttemptStatus.IN_PROGRESS.value,
                StepAttempt.lease_holder_id == user_id,
                StepAttempt.lease_expires_at > current,
            )
            .limit(1)
        )
        if existing_lease is not None:
            resp = ClaimNextResponse(
                mode=ClaimMode.SINGLE,
                attempts=[build_attempt_response(db, existing_lease)],
            )
            db.add(
                WorkflowIdempotency(
                    scope_key=scope_key,
                    user_id=user_id,
                    idempotency_key=idempotency_key,
                    request_digest=req_digest,
                    response_payload={"attempt_ids": [str(existing_lease.id)]},
                )
            )
            db.commit()
            return resp
        target_count = 1
    else:
        # Batch reserve mode: respect max_reserved_per_user including active edit lease
        active_lease_count = (
            db.scalar(
                select(func.count(StepAttempt.id)).where(
                    StepAttempt.batch_id == batch.id,
                    StepAttempt.step_id == step.id,
                    StepAttempt.status == StepAttemptStatus.IN_PROGRESS.value,
                    StepAttempt.lease_holder_id == user_id,
                    StepAttempt.lease_expires_at > current,
                )
            )
            or 0
        )
        active_res_count = (
            db.scalar(
                select(func.count(StepReservation.id))
                .join(StepAttempt, StepAttempt.id == StepReservation.attempt_id)
                .where(
                    StepAttempt.batch_id == batch.id,
                    StepAttempt.step_id == step.id,
                    StepReservation.user_id == user_id,
                    StepReservation.released_at.is_(None),
                    StepReservation.expires_at > current,
                )
            )
            or 0
        )
        remaining_quota = max(0, step.max_reserved_per_user - (active_lease_count + active_res_count))
        target_count = min(count, remaining_quota)
        if target_count <= 0:
            db.commit()
            return None

    # Fetch candidate ready attempts ordered by priority DESC, created_at ASC, id ASC with SKIP LOCKED
    candidates = list(
        db.scalars(
            select(StepAttempt)
            .join(WorkItem, WorkItem.id == StepAttempt.work_item_id)
            .join(SourceItem, SourceItem.id == WorkItem.source_item_id)
            .where(
                StepAttempt.batch_id == batch.id,
                StepAttempt.step_id == step.id,
                StepAttempt.status == StepAttemptStatus.READY.value,
                WorkItem.lifecycle == WorkItemLifecycle.ACTIVE.value,
                or_(StepAttempt.designated_user_id.is_(None), StepAttempt.designated_user_id == user_id),
            )
            .order_by(SourceItem.priority.desc(), StepAttempt.created_at.asc(), StepAttempt.id.asc())
            .with_for_update(of=StepAttempt, skip_locked=True)
        ).all()
    )

    claimed_pairs: list[tuple[StepAttempt, StepReservation | None]] = []
    for candidate in candidates:
        if len(claimed_pairs) >= target_count:
            break
        if _is_attempt_blocked_for_user(db, candidate, step, user_id, current):
            continue

        if step.claim_mode == ClaimMode.SINGLE.value:
            candidate.status = StepAttemptStatus.IN_PROGRESS.value
            candidate.lease_holder_id = user_id
            candidate.lease_generation += 1
            candidate.lease_expires_at = current + timedelta(seconds=step.lease_seconds)
            if candidate.started_at is None:
                candidate.started_at = current
            candidate.updated_at = current
            claimed_pairs.append((candidate, None))
        else:
            res = StepReservation(
                attempt_id=candidate.id,
                user_id=user_id,
                claim_request_id=idempotency_key,
                expires_at=current + timedelta(seconds=step.reservation_seconds),
            )
            db.add(res)
            db.flush()
            claimed_pairs.append((candidate, res))

    if not claimed_pairs:
        db.commit()
        return None

    db.add(
        WorkflowIdempotency(
            scope_key=scope_key,
            user_id=user_id,
            idempotency_key=idempotency_key,
            request_digest=req_digest,
            response_payload={"attempt_ids": [str(a.id) for a, _ in claimed_pairs]},
        )
    )
    db.commit()

    return ClaimNextResponse(
        mode=ClaimMode(step.claim_mode),
        attempts=[build_attempt_response(db, a, reservation=r) for a, r in claimed_pairs],
    )


def open_reserved_attempt(
    db: Session,
    *,
    workspace_id: UUID,
    attempt_id: UUID,
    user_id: UUID,
    now: datetime | None = None,
) -> StepAttemptResponse:
    """Convert a user's active reservation into an edit lease (re-checking eligibility)."""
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

    eligible = get_eligible_user_ids_for_step(db, workspace_id, step)
    if user_id not in eligible:
        raise WorkflowError(403, WorkflowErrorCode.NOT_ELIGIBLE, "User is no longer eligible for this step")

    # If the user already holds an active edit lease on this attempt, resume it directly
    if (
        attempt.status == StepAttemptStatus.IN_PROGRESS.value
        and attempt.lease_holder_id == user_id
        and attempt.lease_expires_at is not None
        and attempt.lease_expires_at > current
    ):
        db.commit()
        return build_attempt_response(db, attempt)

    reservation = db.scalar(
        select(StepReservation)
        .where(
            StepReservation.attempt_id == attempt.id,
            StepReservation.user_id == user_id,
            StepReservation.released_at.is_(None),
            StepReservation.expires_at > current,
        )
        .with_for_update()
    )
    if reservation is None or attempt.status != StepAttemptStatus.READY.value:
        raise WorkflowError(409, WorkflowErrorCode.RESERVATION_INVALID, "No valid reservation for this attempt")

    # Ensure user is not already actively editing another attempt in the same step
    other_active = db.scalar(
        select(StepAttempt.id).where(
            StepAttempt.batch_id == attempt.batch_id,
            StepAttempt.step_id == attempt.step_id,
            StepAttempt.status == StepAttemptStatus.IN_PROGRESS.value,
            StepAttempt.lease_holder_id == user_id,
            StepAttempt.lease_expires_at > current,
            StepAttempt.id != attempt.id,
        )
    )
    if other_active is not None:
        raise WorkflowError(
            409,
            WorkflowErrorCode.LEASE_EXPIRED_OR_STALE,
            "Finish or release your currently open attempt before opening another",
        )

    reservation.released_at = current
    attempt.status = StepAttemptStatus.IN_PROGRESS.value
    attempt.lease_holder_id = user_id
    attempt.lease_generation += 1
    attempt.lease_expires_at = current + timedelta(seconds=step.lease_seconds)
    if attempt.started_at is None:
        attempt.started_at = current
    attempt.updated_at = current
    db.commit()
    return build_attempt_response(db, attempt)


def release_remaining(
    db: Session,
    *,
    workspace_id: UUID,
    batch_id: UUID,
    step_id: UUID,
    user_id: UUID,
    now: datetime | None = None,
) -> int:
    """Release all unstarted reservations and any open edit lease for user in this step (preserving drafts)."""
    current = _utcnow(now)
    released = 0

    reservations = list(
        db.scalars(
            select(StepReservation)
            .join(StepAttempt, StepAttempt.id == StepReservation.attempt_id)
            .where(
                StepAttempt.workspace_id == workspace_id,
                StepAttempt.batch_id == batch_id,
                StepAttempt.step_id == step_id,
                StepReservation.user_id == user_id,
                StepReservation.released_at.is_(None),
            )
            .with_for_update()
        ).all()
    )
    for res in reservations:
        res.released_at = current
        released += 1

    active_leases = list(
        db.scalars(
            select(StepAttempt)
            .where(
                StepAttempt.workspace_id == workspace_id,
                StepAttempt.batch_id == batch_id,
                StepAttempt.step_id == step_id,
                StepAttempt.status == StepAttemptStatus.IN_PROGRESS.value,
                StepAttempt.lease_holder_id == user_id,
            )
            .with_for_update()
        ).all()
    )
    for attempt in active_leases:
        attempt.status = StepAttemptStatus.READY.value
        attempt.lease_holder_id = None
        attempt.lease_expires_at = None
        attempt.lease_generation += 1
        attempt.updated_at = current
        released += 1

    db.commit()
    return released


def assign_attempt(
    db: Session,
    *,
    workspace_id: UUID,
    attempt_id: UUID,
    target_user_id: UUID | None,
    now: datetime | None = None,
) -> StepAttemptResponse:
    """Admin designates or reassigns an attempt, revoking previous lease/reservations atomically."""
    current = _utcnow(now)
    attempt = db.scalar(
        select(StepAttempt)
        .where(StepAttempt.id == attempt_id, StepAttempt.workspace_id == workspace_id)
        .with_for_update()
    )
    if attempt is None:
        raise WorkflowError(404, WorkflowErrorCode.ATTEMPT_NOT_FOUND, "Step attempt not found")
    if attempt.status not in (StepAttemptStatus.READY.value, StepAttemptStatus.IN_PROGRESS.value):
        raise WorkflowError(409, WorkflowErrorCode.ATTEMPT_TERMINATED, "Terminated attempts cannot be reassigned")

    batch = db.get(Batch, attempt.batch_id)
    step = db.get(BatchStep, attempt.step_id)
    if batch is None or step is None:
        raise WorkflowError(404, WorkflowErrorCode.STEP_NOT_FOUND, "Batch step not found")

    if target_user_id is not None:
        eligible = get_eligible_user_ids_for_step(db, workspace_id, step)
        if target_user_id not in eligible:
            raise WorkflowError(403, WorkflowErrorCode.NOT_ELIGIBLE, "Target user is not eligible for this step")
        if step.kind in (StepKind.REVIEW.value, StepKind.ACCEPTANCE.value) and not step.allow_self_review and attempt.input_revision_id:
            rev = db.get(AnnotationRevision, attempt.input_revision_id)
            if rev is not None and rev.author_id == target_user_id:
                raise WorkflowError(
                    409,
                    WorkflowErrorCode.SELF_REVIEW_FORBIDDEN,
                    "Reviewer cannot be assigned to review their own annotation",
                )

    # Revoke any active lease and reservations
    if attempt.status == StepAttemptStatus.IN_PROGRESS.value:
        attempt.status = StepAttemptStatus.READY.value
        attempt.lease_holder_id = None
        attempt.lease_expires_at = None
        attempt.lease_generation += 1

    reservations = list(
        db.scalars(
            select(StepReservation).where(
                StepReservation.attempt_id == attempt.id,
                StepReservation.released_at.is_(None),
            )
        ).all()
    )
    for res in reservations:
        res.released_at = current

    attempt.designated_user_id = target_user_id
    attempt.updated_at = current
    db.commit()
    return build_attempt_response(db, attempt)


def skip_attempt(
    db: Session,
    *,
    workspace_id: UUID,
    attempt_id: UUID,
    user_id: UUID,
    lease_generation: int,
    reason: str = "",
    cooldown_seconds: int = 600,
    now: datetime | None = None,
) -> StepAttemptResponse:
    current = _utcnow(now)
    attempt = db.scalar(
        select(StepAttempt)
        .where(StepAttempt.id == attempt_id, StepAttempt.workspace_id == workspace_id)
        .with_for_update()
    )
    if attempt is None:
        raise WorkflowError(404, WorkflowErrorCode.ATTEMPT_NOT_FOUND, "Step attempt not found")
    if (
        attempt.status != StepAttemptStatus.IN_PROGRESS.value
        or attempt.lease_holder_id != user_id
        or attempt.lease_generation != lease_generation
        or (attempt.lease_expires_at is not None and attempt.lease_expires_at <= current)
    ):
        raise WorkflowError(409, WorkflowErrorCode.LEASE_EXPIRED_OR_STALE, "Lease is expired or stale")

    attempt.status = StepAttemptStatus.READY.value
    attempt.lease_holder_id = None
    attempt.lease_expires_at = None
    attempt.lease_generation += 1
    attempt.updated_at = current
    db.add(
        WorkItemSkip(
            work_item_id=attempt.work_item_id,
            step_id=attempt.step_id,
            user_id=user_id,
            cooldown_until=current + timedelta(seconds=cooldown_seconds),
            reason=reason,
        )
    )
    db.commit()
    return build_attempt_response(db, attempt)


def cancel_work_item(
    db: Session,
    *,
    workspace_id: UUID,
    work_item_id: UUID,
    reason: str,
    now: datetime | None = None,
) -> WorkItemLifecycle:
    current = _utcnow(now)
    wi = db.scalar(
        select(WorkItem)
        .where(WorkItem.id == work_item_id, WorkItem.workspace_id == workspace_id)
        .with_for_update()
    )
    if wi is None:
        raise WorkflowError(404, WorkflowErrorCode.WORK_ITEM_NOT_FOUND, "Work item not found")
    if wi.lifecycle != WorkItemLifecycle.ACTIVE.value:
        raise WorkflowError(409, WorkflowErrorCode.ATTEMPT_TERMINATED, "Work item is already closed")

    wi.lifecycle = WorkItemLifecycle.CANCELLED.value
    wi.cancelled_reason = reason
    wi.updated_at = current

    active_attempts = list(
        db.scalars(
            select(StepAttempt)
            .where(
                StepAttempt.work_item_id == wi.id,
                StepAttempt.status.in_((StepAttemptStatus.READY.value, StepAttemptStatus.IN_PROGRESS.value)),
            )
            .with_for_update()
        ).all()
    )
    for attempt in active_attempts:
        attempt.status = StepAttemptStatus.CANCELLED.value
        attempt.lease_holder_id = None
        attempt.lease_expires_at = None
        attempt.lease_generation += 1
        attempt.finished_at = current
        attempt.updated_at = current

        reservations = list(
            db.scalars(
                select(StepReservation).where(
                    StepReservation.attempt_id == attempt.id,
                    StepReservation.released_at.is_(None),
                )
            ).all()
        )
        for res in reservations:
            res.released_at = current

    db.commit()
    return WorkItemLifecycle.CANCELLED

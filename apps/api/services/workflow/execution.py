"""Draft save, lease renewal, annotation submit, and review approve/return (W1, W2, W3)."""

from datetime import datetime, timedelta, timezone
import hashlib
import json
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from apps.api.core.errors import CedarError, TemplateError, WorkflowError
from apps.api.db.models.dialogue import GraphRevision
from apps.api.db.models.templates import Batch, TemplateVersion
from apps.api.db.models.workflow import (
    AcceptedItem,
    AnnotationRevision,
    BatchStep,
    StepAttempt,
    WorkItem,
    WorkflowIdempotency,
)
from apps.api.enums.templates import TemplateErrorCode, TemplateRendererKey
from apps.api.enums.workflow import (
    StepAttemptStatus,
    StepKind,
    WorkItemLifecycle,
    WorkflowErrorCode,
)
from apps.api.schemas.workflow import (
    DraftSnapshotResponse,
    StepAttemptResponse,
    SubmissionResultResponse,
)
from apps.api.services.drafts import close_draft, save_draft
from apps.api.services.groups import get_eligible_user_ids_for_step
from apps.api.services.workflow.setup import attempt_draft_key, build_attempt_response
from packages.contracts.dialogue import compute_graph_digest, validate_dialogue_graph
from packages.contracts.templates import validate_sample_payload


def _utcnow(now: datetime | None = None) -> datetime:
    return now or datetime.now(timezone.utc)


def _digest(payload: dict[str, Any]) -> str:
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
    ).hexdigest()


def assert_active_lease_holder(
    db: Session,
    attempt: StepAttempt,
    batch: Batch,
    step: BatchStep,
    user_id: UUID,
    lease_generation: int,
    now: datetime,
) -> None:
    if attempt.status in (
        StepAttemptStatus.COMPLETED.value,
        StepAttemptStatus.RETURNED.value,
        StepAttemptStatus.CANCELLED.value,
    ):
        raise WorkflowError(409, WorkflowErrorCode.ATTEMPT_TERMINATED, "Attempt is already terminated")

    eligible = get_eligible_user_ids_for_step(db, attempt.workspace_id, batch.project_id, step)
    if user_id not in eligible:
        raise WorkflowError(403, WorkflowErrorCode.NOT_ELIGIBLE, "User is no longer eligible for this step")

    if (
        attempt.status != StepAttemptStatus.IN_PROGRESS.value
        or attempt.lease_holder_id != user_id
        or attempt.lease_generation != lease_generation
        or attempt.lease_expires_at is None
        or attempt.lease_expires_at <= now
    ):
        raise WorkflowError(
            409,
            WorkflowErrorCode.LEASE_EXPIRED_OR_STALE,
            "Edit lease is expired or superseded by a newer generation",
        )


def save_attempt_draft(
    db: Session,
    *,
    workspace_id: UUID,
    attempt_id: UUID,
    user_id: UUID,
    lease_generation: int,
    payload: dict[str, Any],
    expected_version: int,
    request_id: str,
    now: datetime | None = None,
) -> DraftSnapshotResponse:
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
    snapshot = save_draft(
        db,
        key=attempt_draft_key(attempt),
        payload=payload,
        expected_version=expected_version,
        actor_user_id=user_id,
        request_id=request_id,
    )
    db.commit()
    return snapshot


def renew_attempt_lease(
    db: Session,
    *,
    workspace_id: UUID,
    attempt_id: UUID,
    user_id: UUID,
    lease_generation: int,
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

    batch = db.get(Batch, attempt.batch_id)
    step = db.get(BatchStep, attempt.step_id)
    if batch is None or step is None:
        raise WorkflowError(404, WorkflowErrorCode.STEP_NOT_FOUND, "Batch step not found")

    assert_active_lease_holder(db, attempt, batch, step, user_id, lease_generation, current)
    attempt.lease_expires_at = current + timedelta(seconds=step.lease_seconds)
    attempt.updated_at = current
    db.commit()
    return build_attempt_response(db, attempt)


def _advance_or_accept(
    db: Session,
    *,
    attempt: StepAttempt,
    work_item: WorkItem,
    current_step: BatchStep,
    revision_id: UUID,
    now: datetime,
) -> tuple[UUID | None, UUID | None]:
    next_step = db.scalar(
        select(BatchStep)
        .where(BatchStep.batch_id == attempt.batch_id, BatchStep.step_order > current_step.step_order)
        .order_by(BatchStep.step_order.asc())
        .limit(1)
    )
    if next_step is not None:
        max_round = (
            db.scalar(
                select(func.max(StepAttempt.round)).where(
                    StepAttempt.work_item_id == work_item.id,
                    StepAttempt.step_id == next_step.id,
                )
            )
            or 0
        )
        next_attempt = StepAttempt(
            workspace_id=attempt.workspace_id,
            batch_id=attempt.batch_id,
            work_item_id=work_item.id,
            step_id=next_step.id,
            round=max_round + 1,
            status=StepAttemptStatus.READY.value,
            input_revision_id=revision_id,
        )
        db.add(next_attempt)
        db.flush()
        return next_attempt.id, None

    # Final step -> complete work item and create unique AcceptedItem
    work_item.lifecycle = WorkItemLifecycle.COMPLETED.value
    work_item.updated_at = now
    existing_accepted = db.scalar(
        select(AcceptedItem).where(AcceptedItem.source_item_id == work_item.source_item_id)
    )
    if existing_accepted is not None:
        return None, existing_accepted.id

    accepted = AcceptedItem(
        workspace_id=attempt.workspace_id,
        source_item_id=work_item.source_item_id,
        accepted_revision_id=revision_id,
        final_attempt_id=attempt.id,
    )
    db.add(accepted)
    db.flush()
    return None, accepted.id


def submit_annotation(
    db: Session,
    *,
    workspace_id: UUID,
    attempt_id: UUID,
    user_id: UUID,
    lease_generation: int,
    payload: dict[str, Any],
    expected_draft_version: int | None,
    idempotency_key: str,
    now: datetime | None = None,
) -> SubmissionResultResponse:
    current = _utcnow(now)
    scope_key = f"submit:{attempt_id}"
    req_digest = _digest({"payload": payload, "expected_draft_version": expected_draft_version})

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
                "Submission idempotency key reused with different payload",
            )
        attempt_row = db.get(StepAttempt, attempt_id)
        if attempt_row is None:
            raise WorkflowError(404, WorkflowErrorCode.ATTEMPT_NOT_FOUND, "Step attempt not found")
        wi_row = db.get(WorkItem, attempt_row.work_item_id)
        return SubmissionResultResponse(
            attempt=build_attempt_response(db, attempt_row),
            work_item_lifecycle=WorkItemLifecycle(wi_row.lifecycle) if wi_row else WorkItemLifecycle.ACTIVE,
            next_attempt_id=UUID(idem.response_payload["next_attempt_id"])
            if idem.response_payload.get("next_attempt_id")
            else None,
            accepted_item_id=UUID(idem.response_payload["accepted_item_id"])
            if idem.response_payload.get("accepted_item_id")
            else None,
        )

    attempt = db.scalar(
        select(StepAttempt)
        .where(StepAttempt.id == attempt_id, StepAttempt.workspace_id == workspace_id)
        .with_for_update()
    )
    if attempt is None:
        raise WorkflowError(404, WorkflowErrorCode.ATTEMPT_NOT_FOUND, "Step attempt not found")

    work_item = db.scalar(select(WorkItem).where(WorkItem.id == attempt.work_item_id).with_for_update())
    batch = db.get(Batch, attempt.batch_id)
    step = db.get(BatchStep, attempt.step_id)
    if work_item is None or batch is None or step is None:
        raise WorkflowError(404, WorkflowErrorCode.STEP_NOT_FOUND, "Workflow context not found")
    if step.kind != StepKind.ANNOTATE.value:
        raise WorkflowError(409, WorkflowErrorCode.INVALID_STEP_CONFIG, "Use review endpoint for review steps")
    if work_item.lifecycle != WorkItemLifecycle.ACTIVE.value:
        raise WorkflowError(409, WorkflowErrorCode.ATTEMPT_TERMINATED, "Work item is no longer active")

    assert_active_lease_holder(db, attempt, batch, step, user_id, lease_generation, current)

    version = db.get(TemplateVersion, batch.template_version_id)
    if version is None:
        raise TemplateError(404, TemplateErrorCode.VERSION_NOT_FOUND, "Template version not found")

    is_dialogue_graph = version.renderer_key == TemplateRendererKey.DIALOGUE_GRAPH.value
    dialogue_graph: dict[str, Any] | None = None
    if is_dialogue_graph:
        dialogue_graph = payload["graph"] if isinstance(payload.get("graph"), dict) else payload
        graph_issues = validate_dialogue_graph(dialogue_graph)
        if graph_issues:
            raise CedarError(
                422,
                "dialogue.graph_invalid",
                "Dialogue graph failed validation",
                details=[i.to_dict() for i in graph_issues],
            )
    else:
        issues = validate_sample_payload(
            input_schema={"type": "object", "properties": {}},
            annotation_schema=version.annotation_schema,
            input_payload={},
            annotation_payload=payload,
        )
        if issues:
            raise TemplateError(
                422,
                TemplateErrorCode.SAMPLE_VALIDATION_FAILED,
                "Annotation payload failed template validation",
                details=[i.to_dict() for i in issues],
            )

    close_draft(db, key=attempt_draft_key(attempt), expected_version=expected_draft_version, actor_user_id=user_id)

    revision = AnnotationRevision(
        workspace_id=workspace_id,
        source_item_id=work_item.source_item_id,
        template_version_id=batch.template_version_id,
        payload={"graph_revision_ref": True} if is_dialogue_graph else dict(payload),
        previous_revision_id=attempt.input_revision_id,
        author_id=user_id,
        created_at=current,
    )
    db.add(revision)
    db.flush()

    if is_dialogue_graph and dialogue_graph is not None:
        db.add(
            GraphRevision(
                revision_id=revision.id,
                workspace_id=workspace_id,
                schema_version=int(dialogue_graph["schema_version"]),
                template_id=batch.template_id,
                template_version_id=batch.template_version_id,
                graph_snapshot=dict(dialogue_graph),
                canonical_digest=compute_graph_digest(dialogue_graph),
                created_at=current,
            )
        )
        db.flush()

    attempt.status = StepAttemptStatus.COMPLETED.value
    attempt.submitted_revision_id = revision.id
    attempt.lease_expires_at = None
    attempt.finished_at = current
    attempt.updated_at = current

    next_attempt_id, accepted_item_id = _advance_or_accept(
        db,
        attempt=attempt,
        work_item=work_item,
        current_step=step,
        revision_id=revision.id,
        now=current,
    )

    db.add(
        WorkflowIdempotency(
            scope_key=scope_key,
            user_id=user_id,
            idempotency_key=idempotency_key,
            request_digest=req_digest,
            response_payload={
                "next_attempt_id": str(next_attempt_id) if next_attempt_id else None,
                "accepted_item_id": str(accepted_item_id) if accepted_item_id else None,
            },
        )
    )
    db.commit()
    return SubmissionResultResponse(
        attempt=build_attempt_response(db, attempt),
        work_item_lifecycle=WorkItemLifecycle(work_item.lifecycle),
        next_attempt_id=next_attempt_id,
        accepted_item_id=accepted_item_id,
    )


def submit_review_decision(
    db: Session,
    *,
    workspace_id: UUID,
    attempt_id: UUID,
    user_id: UUID,
    lease_generation: int,
    approved: bool,
    return_to_step_id: UUID | None,
    return_reason: str | None,
    idempotency_key: str,
    now: datetime | None = None,
) -> SubmissionResultResponse:
    current = _utcnow(now)
    scope_key = f"review:{attempt_id}"
    req_digest = _digest(
        {
            "approved": approved,
            "return_to_step_id": str(return_to_step_id) if return_to_step_id else None,
            "return_reason": return_reason,
        }
    )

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
                "Review idempotency key reused with different decision",
            )
        attempt_row = db.get(StepAttempt, attempt_id)
        if attempt_row is None:
            raise WorkflowError(404, WorkflowErrorCode.ATTEMPT_NOT_FOUND, "Step attempt not found")
        wi_row = db.get(WorkItem, attempt_row.work_item_id)
        return SubmissionResultResponse(
            attempt=build_attempt_response(db, attempt_row),
            work_item_lifecycle=WorkItemLifecycle(wi_row.lifecycle) if wi_row else WorkItemLifecycle.ACTIVE,
            next_attempt_id=UUID(idem.response_payload["next_attempt_id"])
            if idem.response_payload.get("next_attempt_id")
            else None,
            accepted_item_id=UUID(idem.response_payload["accepted_item_id"])
            if idem.response_payload.get("accepted_item_id")
            else None,
        )

    attempt = db.scalar(
        select(StepAttempt)
        .where(StepAttempt.id == attempt_id, StepAttempt.workspace_id == workspace_id)
        .with_for_update()
    )
    if attempt is None:
        raise WorkflowError(404, WorkflowErrorCode.ATTEMPT_NOT_FOUND, "Step attempt not found")

    work_item = db.scalar(select(WorkItem).where(WorkItem.id == attempt.work_item_id).with_for_update())
    batch = db.get(Batch, attempt.batch_id)
    step = db.get(BatchStep, attempt.step_id)
    if work_item is None or batch is None or step is None:
        raise WorkflowError(404, WorkflowErrorCode.STEP_NOT_FOUND, "Workflow context not found")
    if step.kind not in (StepKind.REVIEW.value, StepKind.ACCEPTANCE.value):
        raise WorkflowError(409, WorkflowErrorCode.INVALID_STEP_CONFIG, "Use submit endpoint for annotate steps")
    if work_item.lifecycle != WorkItemLifecycle.ACTIVE.value:
        raise WorkflowError(409, WorkflowErrorCode.ATTEMPT_TERMINATED, "Work item is no longer active")

    assert_active_lease_holder(db, attempt, batch, step, user_id, lease_generation, current)

    if attempt.input_revision_id is None:
        raise WorkflowError(409, WorkflowErrorCode.INVALID_STEP_CONFIG, "Review attempt has no input revision")

    input_rev = db.get(AnnotationRevision, attempt.input_revision_id)
    if not step.allow_self_review and input_rev is not None and input_rev.author_id == user_id:
        raise WorkflowError(
            403,
            WorkflowErrorCode.SELF_REVIEW_FORBIDDEN,
            "Reviewer cannot approve or review their own annotation submission",
        )

    next_attempt_id: UUID | None = None
    accepted_item_id: UUID | None = None

    if approved:
        attempt.status = StepAttemptStatus.COMPLETED.value
        attempt.submitted_revision_id = attempt.input_revision_id
        attempt.lease_expires_at = None
        attempt.finished_at = current
        attempt.updated_at = current
        next_attempt_id, accepted_item_id = _advance_or_accept(
            db,
            attempt=attempt,
            work_item=work_item,
            current_step=step,
            revision_id=attempt.input_revision_id,
            now=current,
        )
    else:
        if return_to_step_id is None:
            target_step = db.scalar(
                select(BatchStep)
                .where(BatchStep.batch_id == attempt.batch_id, BatchStep.step_order < step.step_order)
                .order_by(BatchStep.step_order.asc())
                .limit(1)
            )
        else:
            target_step = db.scalar(
                select(BatchStep).where(
                    BatchStep.id == return_to_step_id,
                    BatchStep.batch_id == attempt.batch_id,
                )
            )
        if target_step is None or target_step.step_order >= step.step_order:
            raise WorkflowError(
                422,
                WorkflowErrorCode.INVALID_RETURN_TARGET,
                "Return target must be an earlier step in the same batch",
            )

        attempt.status = StepAttemptStatus.RETURNED.value
        attempt.return_reason = (return_reason or "").strip() or "Returned for revision"
        attempt.lease_expires_at = None
        attempt.finished_at = current
        attempt.updated_at = current

        max_round = (
            db.scalar(
                select(func.max(StepAttempt.round)).where(
                    StepAttempt.work_item_id == work_item.id,
                    StepAttempt.step_id == target_step.id,
                )
            )
            or 0
        )
        rework = StepAttempt(
            workspace_id=workspace_id,
            batch_id=attempt.batch_id,
            work_item_id=work_item.id,
            step_id=target_step.id,
            round=max_round + 1,
            status=StepAttemptStatus.READY.value,
            input_revision_id=attempt.input_revision_id,
            return_reason=attempt.return_reason,
        )
        db.add(rework)
        db.flush()
        next_attempt_id = rework.id

    db.add(
        WorkflowIdempotency(
            scope_key=scope_key,
            user_id=user_id,
            idempotency_key=idempotency_key,
            request_digest=req_digest,
            response_payload={
                "next_attempt_id": str(next_attempt_id) if next_attempt_id else None,
                "accepted_item_id": str(accepted_item_id) if accepted_item_id else None,
            },
        )
    )
    db.commit()
    return SubmissionResultResponse(
        attempt=build_attempt_response(db, attempt),
        work_item_lifecycle=WorkItemLifecycle(work_item.lifecycle),
        next_attempt_id=next_attempt_id,
        accepted_item_id=accepted_item_id,
    )

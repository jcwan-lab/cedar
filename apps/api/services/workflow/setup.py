"""Batch step configuration, sample import, and attempt DTO assembly."""

import hashlib
import json
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from apps.api.core.errors import TemplateError, WorkflowError
from apps.api.services.media import with_media_download_urls
from apps.api.db.models.dialogue import GraphRevision
from apps.api.db.models.templates import Batch, TemplateVersion
from apps.api.db.models.workflow import (
    AnnotationRevision,
    BatchStep,
    SourceItem,
    StepAttempt,
    StepReservation,
    WorkItem,
)
from apps.api.db.serialization import to_schema
from apps.api.enums.templates import TemplateErrorCode
from apps.api.enums.workflow import (
    ClaimMode,
    DraftModule,
    StepAttemptStatus,
    StepKind,
    WorkItemLifecycle,
    WorkflowErrorCode,
)
from apps.api.schemas.workflow import (
    StepAssignment,
    BatchStepInput,
    BatchStepResponse,
    SourceItemInput,
    StepAttemptResponse,
    WorkItemSummaryResponse,
)
from apps.api.services.groups import revoke_ineligible_assignments, validate_assignment
from apps.api.services.drafts import DraftKey, load_draft
from packages.contracts.templates import validate_sample_payload


def attempt_draft_key(attempt: StepAttempt) -> DraftKey:
    return DraftKey(
        workspace_id=attempt.workspace_id,
        module=DraftModule.ANNOTATION,
        entity_id=str(attempt.id),
        baseline_ref=str(attempt.input_revision_id or ""),
    )


def build_attempt_response(
    db: Session,
    attempt: StepAttempt,
    *,
    reservation: StepReservation | None = None,
) -> StepAttemptResponse:
    work_item = db.get(WorkItem, attempt.work_item_id)
    source_item = db.get(SourceItem, work_item.source_item_id) if work_item else None
    step = db.get(BatchStep, attempt.step_id)
    input_rev = db.get(AnnotationRevision, attempt.input_revision_id) if attempt.input_revision_id else None
    input_graph_rev = db.get(GraphRevision, attempt.input_revision_id) if attempt.input_revision_id else None
    input_rev_payload = (
        {"graph": dict(input_graph_rev.graph_snapshot)}
        if input_graph_rev is not None
        else (dict(input_rev.payload) if input_rev is not None else None)
    )
    draft = load_draft(db, attempt_draft_key(attempt))

    return StepAttemptResponse(
        display_id=attempt.display_id,
        id=attempt.id,
        workspace_id=attempt.workspace_id,
        batch_id=attempt.batch_id,
        work_item_id=attempt.work_item_id,
        source_item_id=source_item.id if source_item else attempt.work_item_id,
        stable_sample_key=source_item.stable_sample_key if source_item else "",
        step_id=attempt.step_id,
        step_kind=StepKind(step.kind) if step else StepKind.ANNOTATE,
        round=attempt.round,
        status=StepAttemptStatus(attempt.status),
        designated_user_id=attempt.designated_user_id,
        input_payload=(
            with_media_download_urls(dict(source_item.input_payload), workspace_id=attempt.workspace_id)
            if source_item
            else {}
        ),
        input_revision_id=attempt.input_revision_id,
        input_revision_payload=input_rev_payload,
        submitted_revision_id=attempt.submitted_revision_id,
        return_reason=attempt.return_reason,
        lease_holder_id=attempt.lease_holder_id,
        lease_generation=attempt.lease_generation,
        lease_expires_at=attempt.lease_expires_at,
        reserved_until=reservation.expires_at if reservation else None,
        draft=draft,
    )


def configure_batch_steps(
    db: Session,
    workspace_id: UUID,
    batch_id: UUID,
    steps: list[BatchStepInput],
    *,
    commit: bool = True,
) -> list[BatchStepResponse]:
    batch = db.scalar(
        select(Batch).where(Batch.id == batch_id, Batch.workspace_id == workspace_id).with_for_update()
    )
    if batch is None:
        raise WorkflowError(404, WorkflowErrorCode.BATCH_NOT_FOUND, "Batch not found")

    if not steps or steps[0].kind != StepKind.ANNOTATE:
        raise WorkflowError(
            422,
            WorkflowErrorCode.INVALID_STEP_CONFIG,
            "The first step of a batch must be an annotate step",
        )

    existing = db.scalar(select(BatchStep.id).where(BatchStep.batch_id == batch.id).limit(1))
    if existing is not None:
        raise WorkflowError(409, WorkflowErrorCode.INVALID_STEP_CONFIG, "Batch steps are already frozen")

    created: list[BatchStep] = []
    for idx, step_in in enumerate(steps, start=1):
        validate_assignment(db, workspace_id, step_in)
        row = BatchStep(
            batch_id=batch.id,
            step_order=idx,
            name=step_in.name,
            kind=step_in.kind.value,
            assigned_user_ids=[str(u) for u in step_in.assigned_user_ids],
            claim_mode=step_in.claim_mode.value,
            lease_seconds=step_in.lease_seconds,
            reservation_seconds=step_in.reservation_seconds,
            max_reserved_per_user=step_in.max_reserved_per_user,
            allow_self_review=step_in.allow_self_review,
            assigned_group_ids=[str(g) for g in step_in.assigned_group_ids],
            inactivity_threshold_seconds=step_in.inactivity_threshold_seconds,
        )
        db.add(row)
        created.append(row)
    db.flush()
    if commit:
        db.commit()
    return [to_schema(r, BatchStepResponse) for r in created]


def list_batch_steps(db: Session, workspace_id: UUID, batch_id: UUID) -> list[BatchStepResponse]:
    batch = db.scalar(select(Batch).where(Batch.id == batch_id, Batch.workspace_id == workspace_id))
    if batch is None:
        raise WorkflowError(404, WorkflowErrorCode.BATCH_NOT_FOUND, "Batch not found")
    rows = db.scalars(
        select(BatchStep).where(BatchStep.batch_id == batch.id).order_by(BatchStep.step_order.asc())
    ).all()
    return [to_schema(r, BatchStepResponse) for r in rows]


def update_batch_step(
    db: Session,
    *,
    workspace_id: UUID,
    batch_id: UUID,
    step_id: UUID,
    claim_mode: ClaimMode | None = None,
    max_reserved_per_user: int | None = None,
    lease_seconds: int | None = None,
    reservation_seconds: int | None = None,
    allow_self_review: bool | None = None,
    assignment: StepAssignment | None = None,
) -> BatchStepResponse:
    batch = db.scalar(select(Batch).where(Batch.id == batch_id, Batch.workspace_id == workspace_id))
    if batch is None:
        raise WorkflowError(404, WorkflowErrorCode.BATCH_NOT_FOUND, "Batch not found")
    if assignment is not None:
        validate_assignment(db, workspace_id, assignment)
    step = db.scalar(select(BatchStep).where(BatchStep.id == step_id, BatchStep.batch_id == batch.id).with_for_update())
    if step is None:
        raise WorkflowError(404, WorkflowErrorCode.STEP_NOT_FOUND, "Batch step not found")
    if assignment is not None:
        step.assigned_user_ids = [str(u) for u in assignment.assigned_user_ids]
        step.assigned_group_ids = [str(g) for g in assignment.assigned_group_ids]
        db.flush()
        revoke_ineligible_assignments(db, workspace_id, step)
    if claim_mode is not None:
        step.claim_mode = claim_mode.value
    if max_reserved_per_user is not None:
        step.max_reserved_per_user = max_reserved_per_user
    if lease_seconds is not None:
        step.lease_seconds = lease_seconds
    if reservation_seconds is not None:
        step.reservation_seconds = reservation_seconds
    if allow_self_review is not None:
        step.allow_self_review = allow_self_review
    db.commit()
    db.refresh(step)
    return to_schema(step, BatchStepResponse)


def set_batch_reviewers(
    db: Session, workspace_id: UUID, batch_id: UUID, assignment: StepAssignment,
) -> None:
    validate_assignment(db, workspace_id, assignment)
    batch = db.scalar(select(Batch).where(Batch.id == batch_id, Batch.workspace_id == workspace_id).with_for_update())
    if batch is None:
        raise WorkflowError(404, WorkflowErrorCode.BATCH_NOT_FOUND, "Batch not found")
    kinds = set(db.scalars(select(BatchStep.kind).where(BatchStep.batch_id == batch.id)))
    if kinds != {StepKind.ANNOTATE.value}:
        raise WorkflowError(409, WorkflowErrorCode.INVALID_STEP_CONFIG, "Only annotation-only batches need reviewers")
    batch.reviewer_user_ids = [str(uid) for uid in assignment.assigned_user_ids]
    batch.reviewer_group_ids = [str(gid) for gid in assignment.assigned_group_ids]
    db.commit()


def import_batch_samples(
    db: Session,
    workspace_id: UUID,
    batch_id: UUID,
    samples: list[SourceItemInput],
) -> list[WorkItemSummaryResponse]:
    batch = db.scalar(select(Batch).where(Batch.id == batch_id, Batch.workspace_id == workspace_id))
    if batch is None:
        raise WorkflowError(404, WorkflowErrorCode.BATCH_NOT_FOUND, "Batch not found")

    first_step = db.scalar(
        select(BatchStep).where(BatchStep.batch_id == batch.id).order_by(BatchStep.step_order.asc()).limit(1)
    )
    if first_step is None:
        raise WorkflowError(409, WorkflowErrorCode.INVALID_STEP_CONFIG, "Configure batch steps before importing samples")

    version = db.get(TemplateVersion, batch.template_version_id)
    if version is None:
        raise TemplateError(404, TemplateErrorCode.VERSION_NOT_FOUND, "Template version not found")

    # Validate all sample inputs before persisting
    all_issues: list[dict[str, str]] = []
    for sample in samples:
        issues = validate_sample_payload(
            input_schema=version.input_schema,
            annotation_schema=version.annotation_schema,
            input_payload=sample.input_payload,
            annotation_payload=None,
        )
        for issue in issues:
            all_issues.append(
                {
                    "sample_key": sample.stable_sample_key,
                    "path": issue.path,
                    "code": issue.code.value,
                    "message": issue.message,
                }
            )
    if all_issues:
        raise TemplateError(
            422,
            TemplateErrorCode.SAMPLE_VALIDATION_FAILED,
            "One or more samples failed template input validation",
            details=all_issues,
        )

    summaries: list[WorkItemSummaryResponse] = []
    for sample in samples:
        digest = hashlib.sha256(
            json.dumps(sample.input_payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        ).hexdigest()
        src = SourceItem(
            workspace_id=workspace_id,
            batch_id=batch.id,
            stable_sample_key=sample.stable_sample_key,
            template_version_id=batch.template_version_id,
            input_payload=dict(sample.input_payload),
            input_artifact_digest=digest,
            priority=sample.priority,
        )
        db.add(src)
        db.flush()

        wi = WorkItem(
            workspace_id=workspace_id,
            batch_id=batch.id,
            source_item_id=src.id,
            lifecycle=WorkItemLifecycle.ACTIVE.value,
        )
        db.add(wi)
        db.flush()

        attempt = StepAttempt(
            workspace_id=workspace_id,
            batch_id=batch.id,
            work_item_id=wi.id,
            step_id=first_step.id,
            round=1,
            status=StepAttemptStatus.READY.value,
        )
        db.add(attempt)
        db.flush()

        summaries.append(
            WorkItemSummaryResponse(
                work_item_id=wi.id,
                source_item_id=src.id,
                stable_sample_key=src.stable_sample_key,
                lifecycle=WorkItemLifecycle.ACTIVE,
                current_attempt_id=attempt.id,
                current_step_id=first_step.id,
                current_status=StepAttemptStatus.READY,
                current_round=1,
            )
        )

    db.commit()
    return summaries

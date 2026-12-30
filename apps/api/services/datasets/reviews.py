"""Dataset-local acceptance of a specific saved answer, retaining the source project's history."""

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy import String, and_, cast, select
from sqlalchemy.orm import Session

from apps.api.core.errors import DatasetError, WorkflowError
from apps.api.db.base import utcnow
from apps.api.db.models.datasets import Dataset, DatasetDraftReview, DatasetMember
from apps.api.db.models.dialogue import GraphRevision
from apps.api.db.models.templates import Batch, TemplateVersion
from apps.api.db.models.workflow import AnnotationRevision, BatchStep, DraftHead, DraftVersion, SourceItem
from apps.api.enums.datasets import DatasetErrorCode
from apps.api.enums.workflow import DraftModule, StepKind, WorkflowErrorCode
from apps.api.schemas.datasets import DatasetDraftReviewInfo, DatasetDraftReviewRequest, DatasetDraftReviewResult
from apps.api.services.annotation_revisions import create_annotation_revision
from apps.api.services.datasets.folders import assert_folder_access
from apps.api.services.groups import eligible_users, get_eligible_user_ids_for_step
from packages.contracts.evaluation import canonical_json_sha256


def lock_dataset(db: Session, workspace_id: UUID, user_id: UUID, dataset_id: UUID) -> Dataset:
    """Serialize member changes, first-time draft saves, review decisions and publication."""
    ds = db.scalar(select(Dataset).where(Dataset.workspace_id == workspace_id, Dataset.id == dataset_id).with_for_update())
    if ds is None:
        raise DatasetError(404, DatasetErrorCode.DATASET_NOT_FOUND, "Dataset not found")
    assert_folder_access(db, workspace_id, user_id, ds.folder_id)
    return ds


@dataclass(frozen=True)
class PendingAnswer:
    member: DatasetMember
    source: SourceItem
    head: DraftHead
    draft: DraftVersion
    accepted: AnnotationRevision
    accepted_payload: dict[str, Any]
    decision: DatasetDraftReview | None


def changed_answers(db: Session, dataset_id: UUID, source_ids: list[UUID] | None) -> list[PendingAnswer]:
    stmt = (
        select(DatasetMember, SourceItem, DraftHead, DraftVersion, AnnotationRevision, GraphRevision, DatasetDraftReview)
        .select_from(DatasetMember)
        .join(SourceItem, SourceItem.id == DatasetMember.source_item_id)
        .join(AnnotationRevision, AnnotationRevision.id == DatasetMember.accepted_revision_id)
        .outerjoin(GraphRevision, GraphRevision.revision_id == AnnotationRevision.id)
        .join(DraftHead, and_(
            DraftHead.workspace_id == DatasetMember.workspace_id,
            DraftHead.module == DraftModule.DATASET.value,
            DraftHead.entity_id == str(dataset_id) + ":" + cast(SourceItem.id, String),
            DraftHead.baseline_ref == cast(AnnotationRevision.id, String),
            DraftHead.is_closed.is_(False),
        ))
        .join(DraftVersion, and_(DraftVersion.draft_id == DraftHead.id, DraftVersion.version == DraftHead.current_version))
        .outerjoin(DatasetDraftReview, DatasetDraftReview.draft_version_id == DraftVersion.id)
        .where(DatasetMember.dataset_id == dataset_id)
        .order_by(SourceItem.stable_sample_key, SourceItem.id)
    )
    if source_ids is not None:
        stmt = stmt.where(SourceItem.id.in_(source_ids))
    result: list[PendingAnswer] = []
    for member, src, head, draft, revision, graph, decision in db.execute(stmt):
        base = {"graph": graph.graph_snapshot} if graph is not None else revision.payload
        if canonical_json_sha256(base) != canonical_json_sha256(draft.payload):
            result.append(PendingAnswer(member, src, head, draft, revision, base, decision))
    return result


def require_accepted_answers(db: Session, dataset_id: UUID, source_ids: list[UUID] | None) -> None:
    pending = changed_answers(db, dataset_id, source_ids)
    if pending:
        raise DatasetError(
            409, DatasetErrorCode.NOT_ACCEPTED, "Changed dataset answers require acceptance",
            details=[{"source_item_id": str(row.source.id), "stable_sample_key": row.source.stable_sample_key,
                      "return_reason": row.decision.reason if row.decision else None} for row in pending],
        )


def can_review(db: Session, source: SourceItem, author_id: UUID | None, user_id: UUID) -> bool:
    if author_id == user_id:
        return False
    batch = db.get(Batch, source.batch_id)
    if batch is None or batch.workspace_id != source.workspace_id:
        return False
    gate = db.scalar(select(BatchStep).where(
        BatchStep.batch_id == batch.id, BatchStep.kind.in_([StepKind.ACCEPTANCE.value, StepKind.REVIEW.value]),
    ).order_by(BatchStep.step_order.desc()).limit(1))
    if gate:
        return user_id in get_eligible_user_ids_for_step(db, source.workspace_id, gate)
    return user_id in eligible_users(
        db, source.workspace_id, [UUID(u) for u in batch.reviewer_user_ids],
        [UUID(g) for g in batch.reviewer_group_ids],
    )


def review_info(db: Session, row: PendingAnswer, user_id: UUID) -> DatasetDraftReviewInfo:
    return DatasetDraftReviewInfo(
        draft_version_id=row.draft.id, can_review=row.decision is None and can_review(db, row.source, row.draft.author_id, user_id),
        return_reason=row.decision.reason if row.decision else None, accepted_payload=row.accepted_payload,
    )


def decide_draft(
    db: Session, workspace_id: UUID, user_id: UUID, dataset_id: UUID, source_item_id: UUID,
    request: DatasetDraftReviewRequest,
) -> DatasetDraftReviewResult:
    lock_dataset(db, workspace_id, user_id, dataset_id)
    recorded = db.scalar(
        select(DatasetDraftReview).join(DraftVersion, DraftVersion.id == DatasetDraftReview.draft_version_id)
        .join(DraftHead, DraftHead.id == DraftVersion.draft_id)
        .where(DatasetDraftReview.draft_version_id == request.draft_version_id,
               DraftHead.workspace_id == workspace_id, DraftHead.module == DraftModule.DATASET.value,
               DraftHead.entity_id == f"{dataset_id}:{source_item_id}")
    )
    if recorded and (recorded.reviewer_id, recorded.approved, recorded.reason) == (user_id, request.approved, request.reason):
        return DatasetDraftReviewResult(approved=recorded.approved, revision_id=recorded.revision_id)

    rows = changed_answers(db, dataset_id, [source_item_id])
    if not rows or rows[0].draft.id != request.draft_version_id or rows[0].decision:
        raise WorkflowError(409, WorkflowErrorCode.DRAFT_VERSION_CONFLICT, "This saved draft is no longer awaiting review")
    row = rows[0]
    if not can_review(db, row.source, row.draft.author_id, user_id):
        raise WorkflowError(403, WorkflowErrorCode.NOT_ELIGIBLE, "An independent reviewer eligible for this sample is required")

    revision_id: UUID | None = None
    if request.approved:
        template = db.get(TemplateVersion, row.accepted.template_version_id)
        if template is None:
            raise DatasetError(409, DatasetErrorCode.TEMPLATE_MISMATCH, "Original template version is unavailable")
        revision = create_annotation_revision(
            db, workspace_id=workspace_id, source_item_id=source_item_id, version=template, payload=row.draft.payload,
            previous_revision_id=row.accepted.id, author_id=row.draft.author_id, current=utcnow(),
        )
        revision_id = revision.id
        row.member.accepted_revision_id = revision.id
        row.member.accepted_revision_created_at = revision.created_at
        row.head.is_closed = True
        row.head.updated_by = user_id
    db.add(DatasetDraftReview(draft_version_id=row.draft.id, reviewer_id=user_id, approved=request.approved,
                              reason=request.reason, revision_id=revision_id))
    db.commit()
    return DatasetDraftReviewResult(approved=request.approved, revision_id=revision_id)

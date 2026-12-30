"""Bounded progress projection with the same count units as the Web overview."""

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from apps.api.db.models.templates import Batch
from apps.api.db.models.workflow import AcceptedItem, SourceItem, StepAttempt
from apps.api.enums.workflow import StepAttemptStatus


@dataclass(frozen=True)
class BatchProgress:
    batch_id: UUID
    batch_name: str
    total_items: int
    accepted_count: int

    @property
    def completion_rate(self) -> float:
        return (
            round(self.accepted_count / self.total_items * 100, 1)
            if self.total_items
            else 0.0
        )


@dataclass(frozen=True)
class ProjectProgress:
    total_batches: int
    total_items: int
    accepted_items: int
    in_progress_items: int
    returned_attempts: int
    batches: tuple[BatchProgress, ...]

    @property
    def overall_completion_rate(self) -> float:
        return (
            round(self.accepted_items / self.total_items * 100, 1)
            if self.total_items
            else 0.0
        )


def project_progress(
    db: Session, workspace_id: UUID, project_id: UUID, *, batch_id: UUID | None = None
) -> ProjectProgress:
    """Count samples once and attempts per round. Never read sample payloads or drafts."""
    selected = select(Batch.id, Batch.name, Batch.created_at).where(
        Batch.workspace_id == workspace_id, Batch.project_id == project_id
    )
    if batch_id is not None:
        selected = selected.where(Batch.id == batch_id)
    batches = selected.cte("selected_batches")
    samples = (
        select(
            SourceItem.batch_id,
            func.count(SourceItem.id).label("total"),
            func.count(AcceptedItem.id).label("accepted"),
        )
        .join(batches, batches.c.id == SourceItem.batch_id)
        .outerjoin(
            AcceptedItem,
            (AcceptedItem.source_item_id == SourceItem.id)
            & (AcceptedItem.workspace_id == workspace_id),
        )
        .where(SourceItem.workspace_id == workspace_id)
        .group_by(SourceItem.batch_id)
        .subquery()
    )
    attempts = (
        select(
            StepAttempt.batch_id,
            func.count()
            .filter(StepAttempt.status == StepAttemptStatus.IN_PROGRESS.value)
            .label("active"),
            func.count()
            .filter(StepAttempt.status == StepAttemptStatus.RETURNED.value)
            .label("returned"),
        )
        .join(batches, batches.c.id == StepAttempt.batch_id)
        .where(StepAttempt.workspace_id == workspace_id)
        .group_by(StepAttempt.batch_id)
        .subquery()
    )
    # Window totals precede LIMIT. The payload size is independent of the number of samples.
    rows = db.execute(
        select(
            batches.c.id,
            batches.c.name,
            samples.c.total,
            samples.c.accepted,
            func.count().over().label("batch_count"),
            func.sum(samples.c.total).over().label("sample_count"),
            func.sum(samples.c.accepted).over().label("accepted_count"),
            func.sum(attempts.c.active).over().label("active_count"),
            func.sum(attempts.c.returned).over().label("return_count"),
        )
        .select_from(batches)
        .outerjoin(samples, samples.c.batch_id == batches.c.id)
        .outerjoin(attempts, attempts.c.batch_id == batches.c.id)
        .order_by(batches.c.created_at.desc(), batches.c.id)
        .limit(10)
    ).all()
    if not rows:
        return ProjectProgress(0, 0, 0, 0, 0, ())
    first = rows[0]
    return ProjectProgress(
        total_batches=int(first.batch_count),
        total_items=int(first.sample_count or 0),
        accepted_items=int(first.accepted_count or 0),
        in_progress_items=int(first.active_count or 0),
        returned_attempts=int(first.return_count or 0),
        batches=tuple(
            BatchProgress(r.id, r.name, r.total or 0, r.accepted or 0) for r in rows
        ),
    )

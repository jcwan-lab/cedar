from datetime import datetime, timezone
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    Boolean, CheckConstraint, DateTime, Float, ForeignKey, ForeignKeyConstraint, Integer, String, Text, UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from apps.api.db.base import Base, DisplayIdMixin
from apps.api.db.models.runner import Runner as Runner, RunnerVersion as RunnerVersion, WorkflowAttempt, WorkflowTask
from apps.api.enums.runner import WorkflowTaskType


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Model(DisplayIdMixin, Base):
    __tablename__ = "models"
    __table_args__ = (
        UniqueConstraint("workspace_id", "name", name="uq_models_ws_name"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    workspace_id: Mapped[UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class ModelVersion(DisplayIdMixin, Base):
    __tablename__ = "model_versions"
    __table_args__ = (
        UniqueConstraint("model_id", "version_label", name="uq_model_versions_label"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    workspace_id: Mapped[UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True)
    model_id: Mapped[UUID] = mapped_column(ForeignKey("models.id", ondelete="CASCADE"), nullable=False, index=True)
    version_label: Mapped[str] = mapped_column(String(128), nullable=False)
    source_type: Mapped[str] = mapped_column(String(32), nullable=False)
    image_digest: Mapped[str | None] = mapped_column(String(512), nullable=True)
    endpoint_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    endpoint_version: Mapped[str | None] = mapped_column(String(128), nullable=True)
    reproducibility_note: Mapped[str] = mapped_column(Text, default="", nullable=False)
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class EvaluationTask(WorkflowTask):
    """Joined subtype: the same UUID addresses a workflow task and its evaluation inputs."""

    __tablename__ = "evaluation_tasks"
    __table_args__ = (
        ForeignKeyConstraint(
            ["id", "task_type"], ["workflow_tasks.id", "workflow_tasks.type"],
            name="fk_evaluation_tasks_type", ondelete="CASCADE",
        ),
        CheckConstraint("task_type = 'evaluation'", name="ck_evaluation_tasks_type"),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True)
    task_type: Mapped[str] = mapped_column(String(32), server_default="evaluation", nullable=False)
    dataset_version_id: Mapped[UUID] = mapped_column(
        ForeignKey("dataset_versions.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    model_version_id: Mapped[UUID] = mapped_column(
        ForeignKey("model_versions.id", ondelete="RESTRICT"), nullable=False, index=True
    )

    __mapper_args__ = {
        "polymorphic_identity": WorkflowTaskType.EVALUATION,
        "inherit_condition": id == WorkflowTask.id,
    }


# Preserve the old import paths without creating duplicate mappings or tables.
EvaluationRun = EvaluationTask
EvaluationAttempt = WorkflowAttempt


class EvaluationMetric(Base):
    __tablename__ = "evaluation_metrics"
    __table_args__ = (
        ForeignKeyConstraint(
            ["run_id", "attempt_id"], ["workflow_attempts.task_id", "workflow_attempts.id"],
            name="fk_evaluation_metrics_task_attempt", ondelete="CASCADE",
        ),
        UniqueConstraint("attempt_id", "metric_key", name="uq_eval_metrics_attempt_key"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    workspace_id: Mapped[UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True)
    run_id: Mapped[UUID] = mapped_column(ForeignKey("evaluation_tasks.id", ondelete="CASCADE"), nullable=False, index=True)
    attempt_id: Mapped[UUID] = mapped_column(nullable=False, index=True)
    metric_key: Mapped[str] = mapped_column(String(128), nullable=False)
    value: Mapped[float] = mapped_column(Float, nullable=False)
    unit: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    direction: Mapped[str] = mapped_column(String(32), default="lower_is_better", nullable=False)
    valid_sample_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    calculator_version: Mapped[str] = mapped_column(String(128), default="1.0.0", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class EvaluationPrediction(Base):
    __tablename__ = "evaluation_predictions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["run_id", "attempt_id"], ["workflow_attempts.task_id", "workflow_attempts.id"],
            name="fk_evaluation_predictions_task_attempt", ondelete="CASCADE",
        ),
        UniqueConstraint("attempt_id", "stable_sample_key", name="uq_eval_preds_attempt_key"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    workspace_id: Mapped[UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True)
    run_id: Mapped[UUID] = mapped_column(ForeignKey("evaluation_tasks.id", ondelete="CASCADE"), nullable=False, index=True)
    attempt_id: Mapped[UUID] = mapped_column(nullable=False, index=True)
    source_item_id: Mapped[UUID] = mapped_column(
        ForeignKey("source_items.id", ondelete="RESTRICT"), nullable=False
    )
    stable_sample_key: Mapped[str] = mapped_column(String(128), nullable=False)
    accepted_revision_id: Mapped[UUID] = mapped_column(
        ForeignKey("annotation_revisions.id", ondelete="RESTRICT"), nullable=False
    )
    reference_payload: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    prediction_payload: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    sample_metrics: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    is_empty_prediction: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

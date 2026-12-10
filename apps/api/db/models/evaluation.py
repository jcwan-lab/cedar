from datetime import datetime, timezone
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from apps.api.db.base import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Runner(Base):
    __tablename__ = "runners"
    __table_args__ = (
        UniqueConstraint("workspace_id", "name", name="uq_runners_ws_name"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    workspace_id: Mapped[UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class RunnerVersion(Base):
    __tablename__ = "runner_versions"
    __table_args__ = (
        UniqueConstraint("runner_id", "version", name="uq_runner_versions_num"),
        UniqueConstraint("workspace_id", "namespace", "workflow_template_name", name="uq_runner_versions_wft"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    workspace_id: Mapped[UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True)
    runner_id: Mapped[UUID] = mapped_column(ForeignKey("runners.id", ondelete="CASCADE"), nullable=False, index=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="draft", nullable=False)
    template_id: Mapped[UUID] = mapped_column(ForeignKey("templates.id", ondelete="RESTRICT"), nullable=False, index=True)
    compatible_template_versions: Mapped[list[int]] = mapped_column(JSONB, default=list, nullable=False)
    namespace: Mapped[str] = mapped_column(String(128), nullable=False)
    workflow_template_name: Mapped[str] = mapped_column(String(128), nullable=False)
    workflow_template_spec: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    spec_digest: Mapped[str] = mapped_column(String(128), nullable=False)
    dependency_digests: Mapped[dict[str, str]] = mapped_column(JSONB, default=dict, nullable=False)
    image_digests: Mapped[list[str]] = mapped_column(JSONB, default=list, nullable=False)
    resource_preset: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    input_schema: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    output_schema: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    published_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class Model(Base):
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


class ModelVersion(Base):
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


class EvaluationRun(Base):
    __tablename__ = "evaluation_runs"
    __table_args__ = (
        Index("ix_eval_runs_ws_status", "workspace_id", "status"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    workspace_id: Mapped[UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True)
    dataset_version_id: Mapped[UUID] = mapped_column(
        ForeignKey("dataset_versions.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    model_version_id: Mapped[UUID] = mapped_column(
        ForeignKey("model_versions.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    runner_version_id: Mapped[UUID] = mapped_column(
        ForeignKey("runner_versions.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    requested_by: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="queued", nullable=False)
    inputs: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    request_snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    latest_attempt_id: Mapped[UUID | None] = mapped_column(nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)


class EvaluationAttempt(Base):
    __tablename__ = "evaluation_attempts"
    __table_args__ = (
        UniqueConstraint("run_id", "attempt_number", name="uq_eval_attempts_run_num"),
        UniqueConstraint("argo_namespace", "argo_workflow_name", name="uq_eval_attempts_argo_name"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    workspace_id: Mapped[UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True)
    run_id: Mapped[UUID] = mapped_column(ForeignKey("evaluation_runs.id", ondelete="CASCADE"), nullable=False, index=True)
    attempt_number: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="queued", nullable=False)
    argo_namespace: Mapped[str] = mapped_column(String(128), nullable=False)
    argo_workflow_name: Mapped[str] = mapped_column(String(128), nullable=False)
    argo_workflow_uid: Mapped[str | None] = mapped_column(String(128), nullable=True)
    argo_phase: Mapped[str | None] = mapped_column(String(64), nullable=True)
    run_manifest_storage_key: Mapped[str] = mapped_column(String(512), nullable=False)
    output_prefix: Mapped[str] = mapped_column(String(512), nullable=False)
    outputs_manifest_digest: Mapped[str | None] = mapped_column(String(128), nullable=True)
    metrics_storage_key: Mapped[str | None] = mapped_column(String(512), nullable=True)
    predictions_storage_key: Mapped[str | None] = mapped_column(String(512), nullable=True)
    alerts: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list, nullable=False)
    node_diagnostics: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list, nullable=False)
    error_code: Mapped[str | None] = mapped_column(String(128), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class EvaluationMetric(Base):
    __tablename__ = "evaluation_metrics"
    __table_args__ = (
        UniqueConstraint("attempt_id", "metric_key", name="uq_eval_metrics_attempt_key"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    workspace_id: Mapped[UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True)
    run_id: Mapped[UUID] = mapped_column(ForeignKey("evaluation_runs.id", ondelete="CASCADE"), nullable=False, index=True)
    attempt_id: Mapped[UUID] = mapped_column(
        ForeignKey("evaluation_attempts.id", ondelete="CASCADE"), nullable=False, index=True
    )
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
        UniqueConstraint("attempt_id", "stable_sample_key", name="uq_eval_preds_attempt_key"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    workspace_id: Mapped[UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True)
    run_id: Mapped[UUID] = mapped_column(ForeignKey("evaluation_runs.id", ondelete="CASCADE"), nullable=False, index=True)
    attempt_id: Mapped[UUID] = mapped_column(
        ForeignKey("evaluation_attempts.id", ondelete="CASCADE"), nullable=False, index=True
    )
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

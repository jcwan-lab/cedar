"""Runner task identity and execution history, independent of evaluation inputs."""

from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import DateTime, Enum, ForeignKey, ForeignKeyConstraint, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, synonym

from apps.api.db.base import Base, DisplayIdMixin, utcnow
from apps.api.enums.runner import WorkflowTaskType


class Runner(DisplayIdMixin, Base):
    __tablename__ = "runners"
    __table_args__ = (
        UniqueConstraint("workspace_id", "name", name="uq_runners_ws_name"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    workspace_id: Mapped[UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class RunnerVersion(DisplayIdMixin, Base):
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
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class WorkflowTask(DisplayIdMixin, Base):
    __tablename__ = "workflow_tasks"
    __table_args__ = (
        Index("ix_workflow_tasks_ws_status", "workspace_id", "status"),
        UniqueConstraint("id", "type", name="uq_workflow_tasks_id_type"),
        UniqueConstraint("id", "workspace_id", name="uq_workflow_tasks_id_workspace"),
        # Creation inserts the task before its first attempt in one transaction.
        ForeignKeyConstraint(
            ["id", "latest_attempt_id"], ["workflow_attempts.task_id", "workflow_attempts.id"],
            name="fk_workflow_tasks_latest", deferrable=True, initially="DEFERRED", use_alter=True,
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    workspace_id: Mapped[UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True)
    type: Mapped[WorkflowTaskType] = mapped_column(
        Enum(
            WorkflowTaskType, native_enum=False, length=32, validate_strings=True,
            values_callable=lambda members: [item.value for item in members],
            create_constraint=True, name="ck_workflow_tasks_type",
        ),
        nullable=False,
    )
    __mapper_args__ = {"polymorphic_on": type, "polymorphic_identity": WorkflowTaskType.GENERAL}

    runner_version_id: Mapped[UUID] = mapped_column(
        ForeignKey("runner_versions.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    requested_by: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="queued", nullable=False)
    inputs: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    request_snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    latest_attempt_id: Mapped[UUID | None] = mapped_column(nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class WorkflowAttempt(Base):
    __tablename__ = "workflow_attempts"
    __table_args__ = (
        UniqueConstraint("task_id", "attempt_number", name="uq_workflow_attempts_task_num"),
        UniqueConstraint("task_id", "id", name="uq_workflow_attempts_task_id"),
        ForeignKeyConstraint(
            ["task_id", "workspace_id"], ["workflow_tasks.id", "workflow_tasks.workspace_id"],
            name="fk_workflow_attempts_task", ondelete="CASCADE",
        ),
        UniqueConstraint("argo_namespace", "argo_workflow_name", name="uq_workflow_attempts_argo_name"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    workspace_id: Mapped[UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True)
    task_id: Mapped[UUID] = mapped_column(nullable=False, index=True)
    run_id = synonym("task_id")  # Compatibility for existing ORM callers.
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
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

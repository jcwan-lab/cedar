from datetime import datetime
from typing import Any, TypedDict
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from apps.api.db.base import Base, CreatedAtMixin, DisplayIdMixin, TimestampMixin, UUIDPrimaryKeyMixin
from apps.api.enums.workflow import (
    ClaimMode,
    DraftModule,
    StepAttemptStatus,
    StepKind,
    WorkItemLifecycle,
)

JSON_COLUMN = JSON().with_variant(JSONB, "postgresql")


def _sql_in(enum_cls: type) -> str:
    return ", ".join(f"'{m.value}'" for m in enum_cls)


class WorkspaceGroup(DisplayIdMixin, UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "workspace_groups"

    workspace_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(128), nullable=False)


class WorkspaceGroupMember(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "workspace_group_members"
    __table_args__ = (UniqueConstraint("group_id", "user_id", name="uq_ws_group_members_group_user"),)

    group_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("workspace_groups.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )


class _ArchivedMemberBinding(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "project_member_roles"
    __table_args__ = (
        UniqueConstraint("project_id", "user_id", "role", name="uq_proj_member_roles"),
        CheckConstraint("role IN ('project_admin', 'annotator', 'reviewer')", name="ck_proj_member_roles_role"),
    )

    project_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    role: Mapped[str] = mapped_column(String(32), nullable=False)


class _ArchivedGroupBinding(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "project_group_roles"
    __table_args__ = (
        UniqueConstraint("project_id", "group_id", "role", name="uq_proj_group_roles"),
        CheckConstraint("role IN ('project_admin', 'annotator', 'reviewer')", name="ck_proj_group_roles_role"),
    )

    project_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    group_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("workspace_groups.id", ondelete="CASCADE"), nullable=False, index=True
    )
    role: Mapped[str] = mapped_column(String(32), nullable=False)


class DraftHead(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "draft_heads"
    __table_args__ = (
        UniqueConstraint("workspace_id", "module", "entity_id", "baseline_ref", name="uq_draft_heads_key"),
        CheckConstraint(f"module IN ({_sql_in(DraftModule)})", name="ck_draft_heads_module"),
    )

    workspace_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    module: Mapped[str] = mapped_column(String(32), nullable=False)
    entity_id: Mapped[str] = mapped_column(String(128), nullable=False)
    baseline_ref: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    current_version: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_closed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    updated_by: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)


class DraftVersion(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "draft_versions"
    __table_args__ = (
        UniqueConstraint("draft_id", "version", name="uq_draft_versions_draft_ver"),
        UniqueConstraint("draft_id", "request_id", name="uq_draft_versions_draft_req"),
    )

    draft_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("draft_heads.id", ondelete="CASCADE"), nullable=False, index=True
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON_COLUMN, nullable=False, default=dict)
    author_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    request_id: Mapped[str] = mapped_column(String(128), nullable=False)


class ArchivedAssignment(TypedDict):
    role: str
    groups: list[str]


class BatchStep(DisplayIdMixin, UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "batch_steps"
    __table_args__ = (
        UniqueConstraint("batch_id", "step_order", name="uq_batch_steps_order"),
        CheckConstraint(f"kind IN ({_sql_in(StepKind)})", name="ck_batch_steps_kind"),
        CheckConstraint(f"claim_mode IN ({_sql_in(ClaimMode)})", name="ck_batch_steps_claim_mode"),
    )

    batch_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("batches.id", ondelete="CASCADE"), nullable=False, index=True
    )
    step_order: Mapped[int] = mapped_column(Integer, nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    assigned_user_ids: Mapped[list[str]] = mapped_column(JSON_COLUMN, nullable=False, default=list)
    # Original configuration is archival only. No eligibility query reads it.
    legacy_assignment: Mapped[ArchivedAssignment | None] = mapped_column(JSON_COLUMN, nullable=True)
    claim_mode: Mapped[str] = mapped_column(String(32), nullable=False, default=ClaimMode.SINGLE.value)
    lease_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=900)
    reservation_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=1800)
    max_reserved_per_user: Mapped[int] = mapped_column(Integer, nullable=False, default=5)
    allow_self_review: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    assigned_group_ids: Mapped[list[str]] = mapped_column(JSON_COLUMN, nullable=False, default=list)
    inactivity_threshold_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=180)


class SourceItem(DisplayIdMixin, UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "source_items"
    __table_args__ = (
        UniqueConstraint("batch_id", "stable_sample_key", name="uq_source_items_batch_key"),
    )

    workspace_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    batch_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("batches.id", ondelete="CASCADE"), nullable=False, index=True
    )
    stable_sample_key: Mapped[str] = mapped_column(String(128), nullable=False)
    template_version_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("template_versions.id", ondelete="RESTRICT"), nullable=False
    )
    input_payload: Mapped[dict[str, Any]] = mapped_column(JSON_COLUMN, nullable=False, default=dict)
    input_artifact_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class WorkItem(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "work_items"
    __table_args__ = (
        CheckConstraint(f"lifecycle IN ({_sql_in(WorkItemLifecycle)})", name="ck_work_items_lifecycle"),
    )

    workspace_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    batch_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("batches.id", ondelete="CASCADE"), nullable=False, index=True
    )
    source_item_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("source_items.id", ondelete="CASCADE"), unique=True, nullable=False, index=True
    )
    lifecycle: Mapped[str] = mapped_column(String(16), nullable=False, default=WorkItemLifecycle.ACTIVE.value)
    cancelled_reason: Mapped[str | None] = mapped_column(Text, nullable=True)


class AnnotationRevision(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "annotation_revisions"

    workspace_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    source_item_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("source_items.id", ondelete="CASCADE"), nullable=False, index=True
    )
    template_version_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("template_versions.id", ondelete="RESTRICT"), nullable=False
    )
    payload: Mapped[dict[str, Any]] = mapped_column(JSON_COLUMN, nullable=False, default=dict)
    previous_revision_id: Mapped[UUID | None] = mapped_column(
        Uuid, ForeignKey("annotation_revisions.id", ondelete="SET NULL"), nullable=True
    )
    author_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)


class StepAttempt(DisplayIdMixin, UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "step_attempts"
    __table_args__ = (
        UniqueConstraint("work_item_id", "step_id", "round", name="uq_step_attempts_item_step_round"),
        CheckConstraint(f"status IN ({_sql_in(StepAttemptStatus)})", name="ck_step_attempts_status"),
        Index("ix_step_attempts_queue", "batch_id", "step_id", "status"),
    )

    workspace_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    batch_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("batches.id", ondelete="CASCADE"), nullable=False, index=True
    )
    work_item_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("work_items.id", ondelete="CASCADE"), nullable=False, index=True
    )
    step_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("batch_steps.id", ondelete="CASCADE"), nullable=False, index=True
    )
    round: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default=StepAttemptStatus.READY.value)

    designated_user_id: Mapped[UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    input_revision_id: Mapped[UUID | None] = mapped_column(
        Uuid, ForeignKey("annotation_revisions.id", ondelete="SET NULL"), nullable=True
    )
    submitted_revision_id: Mapped[UUID | None] = mapped_column(
        Uuid, ForeignKey("annotation_revisions.id", ondelete="SET NULL"), nullable=True
    )
    return_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    lease_holder_id: Mapped[UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    lease_generation: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AcceptedItem(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "accepted_items"

    workspace_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    source_item_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("source_items.id", ondelete="CASCADE"), unique=True, nullable=False, index=True
    )
    accepted_revision_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("annotation_revisions.id", ondelete="RESTRICT"), nullable=False
    )
    final_attempt_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("step_attempts.id", ondelete="RESTRICT"), nullable=False
    )


class StepReservation(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "step_reservations"
    __table_args__ = (
        Index("ix_step_reservations_user_active", "user_id", "released_at", "expires_at"),
    )

    attempt_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("step_attempts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    claim_request_id: Mapped[str] = mapped_column(String(128), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class WorkflowIdempotency(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "workflow_idempotency"
    __table_args__ = (
        UniqueConstraint("scope_key", "user_id", "idempotency_key", name="uq_workflow_idempotency_key"),
    )

    scope_key: Mapped[str] = mapped_column(String(128), nullable=False)
    user_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    request_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    response_payload: Mapped[dict[str, Any]] = mapped_column(JSON_COLUMN, nullable=False, default=dict)


class WorkItemSkip(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "work_item_skips"

    work_item_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("work_items.id", ondelete="CASCADE"), nullable=False, index=True
    )
    step_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("batch_steps.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    cooldown_until: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False, default="")


class ActiveTimeInterval(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "active_time_intervals"
    __table_args__ = (
        UniqueConstraint(
            "attempt_id",
            "user_id",
            "lease_generation",
            "event_seq",
            name="uq_active_time_seq",
        ),
        Index("ix_active_time_user_window", "user_id", "started_at", "ended_at"),
    )

    workspace_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    project_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    attempt_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("step_attempts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    lease_generation: Mapped[int] = mapped_column(Integer, nullable=False)
    event_seq: Mapped[int] = mapped_column(Integer, nullable=False)
    activity_type: Mapped[str] = mapped_column(String(32), nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ended_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    duration_seconds: Mapped[int] = mapped_column(Integer, nullable=False)
    rule_version: Mapped[str] = mapped_column(String(32), nullable=False, default="1.0.0")

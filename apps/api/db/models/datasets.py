from datetime import datetime
from typing import Any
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
from apps.api.enums.datasets import DatasetPurpose, ExportFormat, ExportStatus, ProjectExportMode

JSON_COLUMN = JSON().with_variant(JSONB, "postgresql")


def _sql_in(enum_cls: type) -> str:
    return ", ".join(f"'{m.value}'" for m in enum_cls)


class DatasetFolder(DisplayIdMixin, UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "dataset_folders"

    workspace_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    parent_id: Mapped[UUID | None] = mapped_column(
        Uuid, ForeignKey("dataset_folders.id", ondelete="CASCADE"), nullable=True, index=True
    )
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    template_id: Mapped[UUID | None] = mapped_column(
        Uuid, ForeignKey("templates.id", ondelete="SET NULL"), nullable=True, index=True
    )


class DatasetFolderMember(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "dataset_folder_members"
    __table_args__ = (
        UniqueConstraint("folder_id", "user_id", name="uq_dataset_folder_members_folder_user"),
    )

    workspace_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    folder_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("dataset_folders.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    granted_by: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)


class Dataset(DisplayIdMixin, UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "datasets"

    workspace_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    folder_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("dataset_folders.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    template_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("templates.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    language: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    created_by: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)


class DatasetMember(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "dataset_members"
    __table_args__ = (
        UniqueConstraint("dataset_id", "source_item_id", name="uq_dataset_members_ds_src"),
    )

    workspace_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    dataset_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("datasets.id", ondelete="CASCADE"), nullable=False, index=True
    )
    source_item_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("source_items.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    accepted_revision_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("annotation_revisions.id", ondelete="RESTRICT"), nullable=False
    )
    accepted_revision_created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    regressed_by: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)


class DatasetDraftReview(CreatedAtMixin, Base):
    __tablename__ = "dataset_draft_reviews"

    draft_version_id: Mapped[UUID] = mapped_column(ForeignKey("draft_versions.id", ondelete="CASCADE"), primary_key=True)
    reviewer_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    approved: Mapped[bool] = mapped_column(Boolean, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    revision_id: Mapped[UUID | None] = mapped_column(ForeignKey("annotation_revisions.id", ondelete="RESTRICT"))


class DatasetVersion(DisplayIdMixin, UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "dataset_versions"
    __table_args__ = (
        UniqueConstraint("dataset_id", "version_number", name="uq_dataset_versions_ds_num"),
        CheckConstraint(f"purpose IN ({_sql_in(DatasetPurpose)})", name="ck_dataset_versions_purpose"),
        Index("ix_dataset_versions_split", "workspace_id", "split_batch_id"),
    )

    workspace_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    dataset_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("datasets.id", ondelete="CASCADE"), nullable=False, index=True
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    purpose: Mapped[str] = mapped_column(String(16), nullable=False)
    parent_version_id: Mapped[UUID | None] = mapped_column(
        Uuid, ForeignKey("dataset_versions.id", ondelete="SET NULL"), nullable=True
    )
    split_batch_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    split_seed: Mapped[int | None] = mapped_column(Integer, nullable=True)
    selection_criteria: Mapped[dict[str, Any]] = mapped_column(JSON_COLUMN, nullable=False, default=dict)
    template_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("templates.id", ondelete="RESTRICT"), nullable=False
    )
    template_version_ids: Mapped[list[str]] = mapped_column(JSON_COLUMN, nullable=False, default=list)
    manifest_digest: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    rule_version: Mapped[str] = mapped_column(String(32), nullable=False, default="cedar-manifest-v1")
    published_by: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)


class VersionMember(DisplayIdMixin, UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "version_members"
    __table_args__ = (
        UniqueConstraint("version_id", "source_item_id", name="uq_version_members_ver_src"),
        UniqueConstraint("version_id", "stable_sample_key", name="uq_version_members_ver_key"),
    )

    version_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("dataset_versions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    source_item_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("source_items.id", ondelete="RESTRICT"), nullable=False
    )
    stable_sample_key: Mapped[str] = mapped_column(String(128), nullable=False)
    accepted_revision_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("annotation_revisions.id", ondelete="RESTRICT"), nullable=False
    )
    template_version_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("template_versions.id", ondelete="RESTRICT"), nullable=False
    )
    input_artifact_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    sample_digest: Mapped[str] = mapped_column(String(64), nullable=False)


class ExportRecord(DisplayIdMixin, UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "export_records"
    __table_args__ = (
        CheckConstraint(f"export_format IN ({_sql_in(ExportFormat)})", name="ck_export_records_format"),
        CheckConstraint(f"status IN ({_sql_in(ExportStatus)})", name="ck_export_records_status"),
    )

    workspace_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    dataset_version_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("dataset_versions.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    requested_by: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    recipe_name: Mapped[str] = mapped_column(String(128), nullable=False, default="unspecified")
    export_format: Mapped[str] = mapped_column(String(32), nullable=False, default=ExportFormat.JSONL.value)
    field_mapping: Mapped[dict[str, Any]] = mapped_column(JSON_COLUMN, nullable=False, default=dict)
    transforms: Mapped[dict[str, Any]] = mapped_column(JSON_COLUMN, nullable=False, default=dict)
    exporter_version: Mapped[str] = mapped_column(String(32), nullable=False, default="1.0.0")
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    status: Mapped[str] = mapped_column(String(16), nullable=False, default=ExportStatus.PENDING.value)
    artifact_storage_key: Mapped[str | None] = mapped_column(String(512), nullable=True)
    artifact_digest: Mapped[str | None] = mapped_column(String(64), nullable=True)
    manifest_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    include_attachments: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    attachment_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    job_id: Mapped[UUID | None] = mapped_column(
        Uuid, ForeignKey("background_jobs.id", ondelete="SET NULL"), nullable=True
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ProjectExportTask(DisplayIdMixin, UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "project_export_tasks"
    __table_args__ = (
        CheckConstraint(f"mode IN ({_sql_in(ProjectExportMode)})", name="ck_project_export_tasks_mode"),
        CheckConstraint(f"status IN ({_sql_in(ExportStatus)})", name="ck_project_export_tasks_status"),
        Index("ix_project_export_tasks_ws_proj_created", "workspace_id", "project_id", "created_at"),
    )

    workspace_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    project_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    created_by: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    mode: Mapped[str] = mapped_column(String(16), nullable=False, default=ProjectExportMode.DOWNLOAD.value)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default=ExportStatus.PENDING.value)

    batch_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("batches.id", ondelete="SET NULL"), nullable=True)
    status_filter: Mapped[str] = mapped_column(String(32), nullable=False, default="all")
    search_query: Mapped[str | None] = mapped_column(String(256), nullable=True)
    export_format: Mapped[str | None] = mapped_column(String(32), nullable=True)
    target_dataset_id: Mapped[UUID | None] = mapped_column(
        Uuid, ForeignKey("datasets.id", ondelete="SET NULL"), nullable=True
    )

    filename: Mapped[str | None] = mapped_column(String(256), nullable=True)
    row_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    include_attachments: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    attachment_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    artifact_storage_key: Mapped[str | None] = mapped_column(String(512), nullable=True)
    artifact_digest: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    job_id: Mapped[UUID | None] = mapped_column(
        Uuid, ForeignKey("background_jobs.id", ondelete="SET NULL"), nullable=True, index=True
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

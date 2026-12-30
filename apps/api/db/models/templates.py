from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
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
from apps.api.enums.templates import TemplateOwnership, TemplateRendererKey, TemplateVersionStatus

_OWNERSHIP_SQL = ", ".join(f"'{v.value}'" for v in TemplateOwnership)
_STATUS_SQL = ", ".join(f"'{v.value}'" for v in TemplateVersionStatus)
_RENDERER_SQL = ", ".join(f"'{v.value}'" for v in TemplateRendererKey)

JSON_COLUMN = JSON().with_variant(JSONB, "postgresql")


class Template(DisplayIdMixin, UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "templates"
    __table_args__ = (
        CheckConstraint(f"ownership IN ({_OWNERSHIP_SQL})", name="ck_templates_ownership"),
    )

    workspace_id: Mapped[UUID | None] = mapped_column(
        Uuid, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=True, index=True
    )
    ownership: Mapped[str] = mapped_column(String(16), nullable=False, default=TemplateOwnership.USER.value)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_by: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)


class TemplateVersion(DisplayIdMixin, UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "template_versions"
    __table_args__ = (
        UniqueConstraint("template_id", "version", name="uq_template_versions_template_ver"),
        CheckConstraint(f"status IN ({_STATUS_SQL})", name="ck_template_versions_status"),
        CheckConstraint(f"renderer_key IN ({_RENDERER_SQL})", name="ck_template_versions_renderer"),
    )

    template_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("templates.id", ondelete="CASCADE"), nullable=False, index=True
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default=TemplateVersionStatus.DRAFT.value)
    renderer_key: Mapped[str] = mapped_column(String(32), nullable=False, default=TemplateRendererKey.FORM.value)
    input_schema: Mapped[dict[str, Any]] = mapped_column(JSON_COLUMN, nullable=False, default=dict)
    annotation_schema: Mapped[dict[str, Any]] = mapped_column(JSON_COLUMN, nullable=False, default=dict)
    ui_schema: Mapped[dict[str, Any]] = mapped_column(JSON_COLUMN, nullable=False, default=dict)
    schema_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    component_registry_version: Mapped[str] = mapped_column(String(32), nullable=False)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)


class Project(DisplayIdMixin, UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "projects"

    workspace_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_by: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)


class Batch(DisplayIdMixin, UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    # Explicit dataset re-acceptance fallback for annotation-only batches.
    reviewer_user_ids: Mapped[list[str]] = mapped_column(JSON_COLUMN, nullable=False, default=list)
    reviewer_group_ids: Mapped[list[str]] = mapped_column(JSON_COLUMN, nullable=False, default=list)
    __tablename__ = "batches"

    workspace_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    project_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    template_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("templates.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    template_version_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("template_versions.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    created_by: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

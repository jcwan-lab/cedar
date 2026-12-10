from typing import Any
from uuid import UUID

from sqlalchemy import ForeignKey, Integer, JSON, String, Uuid
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from apps.api.db.base import Base, CreatedAtMixin

JSON_COLUMN = JSON().with_variant(JSONB, "postgresql")


class GraphRevision(CreatedAtMixin, Base):
    """One-to-one immutable Dialogue graph snapshot keyed by annotation_revisions.id."""

    __tablename__ = "graph_revisions"

    revision_id: Mapped[UUID] = mapped_column(
        Uuid,
        ForeignKey("annotation_revisions.id", ondelete="CASCADE"),
        primary_key=True,
        nullable=False,
    )
    workspace_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    schema_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    template_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("templates.id", ondelete="RESTRICT"), nullable=False
    )
    template_version_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("template_versions.id", ondelete="RESTRICT"), nullable=False
    )
    graph_snapshot: Mapped[dict[str, Any]] = mapped_column(JSON_COLUMN, nullable=False)
    canonical_digest: Mapped[str] = mapped_column(String(64), nullable=False, index=True)

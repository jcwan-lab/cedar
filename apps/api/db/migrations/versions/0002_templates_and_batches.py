"""Templates, template versions, projects, and batches (T1)

Revision ID: 0002_templates_and_batches
Revises: 0001_access_control
Create Date: 2026-12-10 23:20:00
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0002_templates_and_batches"
down_revision: str | Sequence[str] | None = "0001_access_control"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "templates",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("workspace_id", sa.Uuid(), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=True),
        sa.Column("ownership", sa.String(length=16), nullable=False, server_default="user"),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_by", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("ownership IN ('system', 'user')", name="ck_templates_ownership"),
    )
    op.create_index("ix_templates_workspace_id", "templates", ["workspace_id"])

    op.create_table(
        "template_versions",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("template_id", sa.Uuid(), sa.ForeignKey("templates.id", ondelete="CASCADE"), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="draft"),
        sa.Column("renderer_key", sa.String(length=32), nullable=False, server_default="form"),
        sa.Column("input_schema", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("annotation_schema", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("ui_schema", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("schema_digest", sa.String(length=64), nullable=False),
        sa.Column("component_registry_version", sa.String(length=32), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("template_id", "version", name="uq_template_versions_template_ver"),
        sa.CheckConstraint("status IN ('draft', 'published')", name="ck_template_versions_status"),
        sa.CheckConstraint("renderer_key IN ('form', 'dialogue_graph')", name="ck_template_versions_renderer"),
    )
    op.create_index("ix_template_versions_template_id", "template_versions", ["template_id"])

    op.create_table(
        "projects",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("workspace_id", sa.Uuid(), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_by", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_projects_workspace_id", "projects", ["workspace_id"])

    op.create_table(
        "batches",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("workspace_id", sa.Uuid(), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("project_id", sa.Uuid(), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("template_id", sa.Uuid(), sa.ForeignKey("templates.id", ondelete="RESTRICT"), nullable=False),
        sa.Column(
            "template_version_id",
            sa.Uuid(),
            sa.ForeignKey("template_versions.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("created_by", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_batches_workspace_id", "batches", ["workspace_id"])
    op.create_index("ix_batches_project_id", "batches", ["project_id"])
    op.create_index("ix_batches_template_id", "batches", ["template_id"])
    op.create_index("ix_batches_template_version_id", "batches", ["template_version_id"])


def downgrade() -> None:
    op.drop_table("batches")
    op.drop_table("projects")
    op.drop_table("template_versions")
    op.drop_table("templates")

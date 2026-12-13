"""add include_attachments and attachment_count to export_records and project_export_tasks

Revision ID: b2d9f3e5c102
Revises: a1c8e2f4b901
Create Date: 2026-12-13 18:55:00.000000
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa

revision: str = "b2d9f3e5c102"
down_revision: str | Sequence[str] | None = "a1c8e2f4b901"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "export_records",
        sa.Column("include_attachments", sa.Boolean(), nullable=False, server_default=sa.text("true")),
    )
    op.add_column(
        "export_records",
        sa.Column("attachment_count", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "project_export_tasks",
        sa.Column("include_attachments", sa.Boolean(), nullable=False, server_default=sa.text("true")),
    )
    op.add_column(
        "project_export_tasks",
        sa.Column("attachment_count", sa.Integer(), nullable=False, server_default="0"),
    )


def downgrade() -> None:
    op.drop_column("project_export_tasks", "attachment_count")
    op.drop_column("project_export_tasks", "include_attachments")
    op.drop_column("export_records", "attachment_count")
    op.drop_column("export_records", "include_attachments")

"""add folder description/template_id and dataset language

Revision ID: 9f2a4c7d1e8b
Revises: 3b1e20a67f18
Create Date: 2026-12-13 01:28:00.000000
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa


revision: str = "9f2a4c7d1e8b"
down_revision: str | Sequence[str] | None = "3b1e20a67f18"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "dataset_folders",
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
    )
    op.add_column(
        "dataset_folders",
        sa.Column("template_id", sa.Uuid(), sa.ForeignKey("templates.id", ondelete="SET NULL"), nullable=True),
    )
    op.create_index("ix_dataset_folders_template_id", "dataset_folders", ["template_id"])
    op.add_column(
        "datasets",
        sa.Column("language", sa.String(length=64), nullable=False, server_default=""),
    )


def downgrade() -> None:
    op.drop_column("datasets", "language")
    op.drop_index("ix_dataset_folders_template_id", table_name="dataset_folders")
    op.drop_column("dataset_folders", "template_id")
    op.drop_column("dataset_folders", "description")

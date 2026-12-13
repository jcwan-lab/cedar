"""add acceptance step kind to batch_steps

Revision ID: 3b1e20a67f18
Revises: 6710d0b2dfd3
Create Date: 2026-12-13 01:23:26.837403
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa


revision: str = '3b1e20a67f18'
down_revision: str | Sequence[str] | None = '6710d0b2dfd3'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint("ck_batch_steps_kind", "batch_steps", type_="check")
    op.create_check_constraint(
        "ck_batch_steps_kind",
        "batch_steps",
        "kind IN ('annotate', 'review', 'acceptance')",
    )


def downgrade() -> None:
    op.drop_constraint("ck_batch_steps_kind", "batch_steps", type_="check")
    op.create_check_constraint(
        "ck_batch_steps_kind",
        "batch_steps",
        "kind IN ('annotate', 'review')",
    )

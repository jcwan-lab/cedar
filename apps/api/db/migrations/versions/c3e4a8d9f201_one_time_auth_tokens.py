"""add one_time_auth_tokens table for invite and password reset tokens

Revision ID: c3e4a8d9f201
Revises: b2d9f3e5c102
Create Date: 2026-12-13 20:20:00.000000
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa

revision: str = "c3e4a8d9f201"
down_revision: str | Sequence[str] | None = "b2d9f3e5c102"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "one_time_auth_tokens",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("purpose", sa.String(length=32), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.CheckConstraint("purpose IN ('invite', 'password_reset')", name="ck_one_time_auth_tokens_purpose"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("token_hash"),
    )
    op.create_index("ix_one_time_auth_tokens_token_hash", "one_time_auth_tokens", ["token_hash"], unique=True)
    op.create_index("ix_one_time_auth_tokens_user_id", "one_time_auth_tokens", ["user_id"], unique=False)
    op.create_index(
        "ix_one_time_auth_tokens_user_purpose",
        "one_time_auth_tokens",
        ["user_id", "purpose", "used_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_one_time_auth_tokens_user_purpose", table_name="one_time_auth_tokens")
    op.drop_index("ix_one_time_auth_tokens_user_id", table_name="one_time_auth_tokens")
    op.drop_index("ix_one_time_auth_tokens_token_hash", table_name="one_time_auth_tokens")
    op.drop_table("one_time_auth_tokens")

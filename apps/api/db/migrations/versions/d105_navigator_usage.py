"""Track execution phase, aggregate context counts and cost after deletion."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "d105_navigator_usage"
down_revision = "d104_navigator"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "navigator_run", sa.Column("stage", sa.String(24), nullable=False, server_default="registered")
    )
    op.add_column("navigator_run", sa.Column("fallback", sa.String(32)))
    op.add_column("navigator_run", sa.Column("navigation", sa.String(20)))
    op.add_column("navigator_run", sa.Column("budget", postgresql.JSONB()))
    op.add_column("navigator_llm_call", sa.Column("workspace_id", sa.Uuid()))
    op.add_column("navigator_llm_call", sa.Column("interface", sa.String()))
    op.add_column("navigator_llm_call", sa.Column("error", sa.String()))
    op.create_index("ix_nav_cost_day", "navigator_llm_call", ["created_at", "workspace_id"])


def downgrade() -> None:
    op.drop_index("ix_nav_cost_day", table_name="navigator_llm_call")
    for name in ("workspace_id", "interface", "error"):
        op.drop_column("navigator_llm_call", name)
    for name in ("stage", "fallback", "navigation", "budget"):
        op.drop_column("navigator_run", name)

"""Retain existing preferences as workspace defaults and optionally scope by guide."""

import sqlalchemy as sa
from alembic import op

revision = "d106_navigator_topics"
down_revision = "d105_navigator_usage"
branch_labels = None
depends_on = None

TABLE = "navigator_memory"
OLD_KEY = "navigator_memory_member_id_key_key"


def upgrade() -> None:
    op.add_column(TABLE, sa.Column("topic", sa.String(64), nullable=False, server_default="workspace"))
    op.drop_constraint(OLD_KEY, TABLE, type_="unique")
    op.create_unique_constraint("uq_nav_memory_topic", TABLE, ["member_id", "topic", "key"])


def downgrade() -> None:
    if op.get_bind().scalar(
        sa.text("SELECT EXISTS (SELECT 1 FROM navigator_memory WHERE topic <> 'workspace')")
    ):
        raise RuntimeError("Scoped preferences cannot be downgraded without losing their scope")
    op.drop_constraint("uq_nav_memory_topic", TABLE, type_="unique")
    op.create_unique_constraint(OLD_KEY, TABLE, ["member_id", "key"])
    op.drop_column(TABLE, "topic")

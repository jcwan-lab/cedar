"""Allow distinct confirmed notes per topic and a personal memory switch."""

import sqlalchemy as sa
from alembic import op

revision = "d109_navigator_memory"
down_revision = "d108_step_assignments"
branch_labels = None
depends_on = None

TABLE = "navigator_memory"


def upgrade() -> None:
    op.create_table(
        "navigator_memory_setting",
        sa.Column(
            "member_id",
            sa.Uuid(),
            sa.ForeignKey("workspace_members.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("enabled", sa.Boolean(), nullable=False),
    )
    op.create_index(
        "uq_nav_memory_fixed",
        TABLE,
        ["member_id", "topic", "key"],
        unique=True,
        postgresql_where=sa.text("key <> 'note'"),
    )
    op.create_index(
        "uq_nav_memory_note",
        TABLE,
        ["member_id", "topic", "value"],
        unique=True,
        postgresql_where=sa.text("key = 'note'"),
    )
    op.drop_constraint("uq_nav_memory_topic", TABLE, type_="unique")


def downgrade() -> None:
    if op.get_bind().scalar(
        sa.text("""
        SELECT EXISTS (SELECT 1 FROM navigator_memory_setting WHERE NOT enabled)
            OR EXISTS (SELECT 1 FROM navigator_memory WHERE key = 'note'
                       GROUP BY member_id, topic HAVING count(*) > 1)
    """)
    ):
        raise RuntimeError(
            "Downgrade would discard disabled settings or distinct notes"
        )
    op.create_unique_constraint(
        "uq_nav_memory_topic", TABLE, ["member_id", "topic", "key"]
    )
    op.drop_index("uq_nav_memory_fixed", table_name=TABLE)
    op.drop_index("uq_nav_memory_note", table_name=TABLE)
    op.drop_table("navigator_memory_setting")

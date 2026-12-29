"""Add private action previews, semantic history and per-call provenance."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "d107_navigator_actions"
down_revision = "d106_navigator_topics"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("navigator_conversation", sa.Column("semantic", JSONB()))
    op.add_column("navigator_message", sa.Column("language", sa.String(10)))
    for name, kind in (
        ("origin", sa.String(24)),
        ("tool_version", sa.Integer()),
        ("outcome", sa.String(40)),
    ):
        op.add_column("navigator_tool_call", sa.Column(name, kind))
    op.add_column("navigator_memory", sa.Column("category", sa.String(24)))
    op.add_column("navigator_memory", sa.Column("importance", sa.Integer()))
    op.add_column(
        "navigator_memory",
        sa.Column(
            "source_id",
            sa.Uuid(),
            sa.ForeignKey("navigator_message.id", ondelete="SET NULL"),
        ),
    )
    op.create_table(
        "navigator_action",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "conversation_id",
            sa.Uuid(),
            sa.ForeignKey("navigator_conversation.id", ondelete="SET NULL"),
        ),
        sa.Column(
            "run_id", sa.Uuid(), sa.ForeignKey("navigator_run.id", ondelete="SET NULL")
        ),
        sa.Column(
            "member_id",
            sa.Uuid(),
            sa.ForeignKey("workspace_members.id", ondelete="SET NULL"),
        ),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column("tool", sa.String(40), nullable=False),
        sa.Column("tool_version", sa.Integer(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("state", sa.String(24), nullable=False),
        sa.Column("payload", JSONB()),
        sa.Column("fingerprint", sa.String(64), nullable=False),
        sa.Column("execution_key", sa.Uuid(), unique=True, nullable=False),
        sa.Column("resource_id", sa.Uuid()),
        sa.Column("attempt_id", sa.Uuid()),
        *(
            sa.Column(name, sa.DateTime(timezone=True), nullable=name == "confirmed_at")
            for name in ("expires_at", "created_at", "updated_at", "confirmed_at")
        ),
        sa.UniqueConstraint("run_id", "version"),
    )
    op.create_index(
        "ix_nav_action_thread", "navigator_action", ["conversation_id", "state"]
    )
    op.execute("""CREATE FUNCTION nav_scrub_detached() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
        NEW.payload := NULL;
        IF NEW.state = 'pending_confirmation' THEN NEW.state := 'cancelled'; END IF;
        RETURN NEW;
    END $$""")
    op.execute("""CREATE TRIGGER nav_detach BEFORE UPDATE OF conversation_id, member_id ON navigator_action
        FOR EACH ROW WHEN (NEW.conversation_id IS NULL OR NEW.member_id IS NULL)
        EXECUTE FUNCTION nav_scrub_detached()""")


def downgrade() -> None:
    if op.get_bind().scalar(
        sa.text("""SELECT EXISTS(SELECT FROM navigator_action)
        OR EXISTS(SELECT FROM navigator_memory WHERE category IS NOT NULL)
        OR EXISTS(SELECT FROM navigator_conversation WHERE semantic IS NOT NULL)""")
    ):
        raise RuntimeError(
            "Retain action receipts, confirmed notes and semantic history before downgrade"
        )
    op.drop_table("navigator_action")
    op.execute("DROP FUNCTION nav_scrub_detached()")
    for table, names in (
        ("memory", ["source_id", "category", "importance"]),
        ("message", ["language"]),
        ("conversation", ["semantic"]),
        ("tool_call", ["origin", "tool_version", "outcome"]),
    ):
        for name in names:
            op.drop_column("navigator_" + table, name)

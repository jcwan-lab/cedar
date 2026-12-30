"""Resolve existing project bindings once, preserving scoped groups and live membership."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "d108_step_assignments"
down_revision = "d107_navigator_actions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("batch_steps", sa.Column("legacy_assignment", JSONB()))
    for table, column in (
        ("batch_steps", "assigned_user_ids"),
        ("batches", "reviewer_user_ids"),
        ("batches", "reviewer_group_ids"),
    ):
        op.add_column(
            table, sa.Column(column, JSONB(), nullable=False, server_default="[]")
        )
        op.alter_column(table, column, server_default=None)

    # Restricted steps never admitted direct bindings, even for the same role.
    # Keep group IDs (not membership snapshots) and intersect with real workspace groups.
    op.execute("""
        UPDATE batch_steps s SET
          legacy_assignment = jsonb_build_object('role', s.allowed_role, 'groups', s.assigned_group_ids),
          assigned_user_ids = CASE WHEN s.assigned_group_ids = '[]'::jsonb THEN COALESCE((
            SELECT jsonb_agg(r.user_id ORDER BY r.user_id)
            FROM project_member_roles r JOIN workspace_members m ON m.user_id = r.user_id
            WHERE r.project_id = b.project_id AND m.workspace_id = b.workspace_id
              AND r.role = s.allowed_role
          ), '[]'::jsonb) ELSE '[]'::jsonb END,
          assigned_group_ids = COALESCE((
            SELECT jsonb_agg(r.group_id ORDER BY r.group_id)
            FROM project_group_roles r JOIN workspace_groups g ON g.id = r.group_id
            WHERE r.project_id = b.project_id AND g.workspace_id = b.workspace_id
              AND r.role = s.allowed_role
              AND (s.assigned_group_ids = '[]'::jsonb OR s.assigned_group_ids ? r.group_id::text)
          ), '[]'::jsonb)
        FROM batches b WHERE b.id = s.batch_id
    """)
    op.execute("""
        UPDATE batches b SET
          reviewer_user_ids = COALESCE((
            SELECT jsonb_agg(r.user_id ORDER BY r.user_id)
            FROM project_member_roles r JOIN workspace_members m ON m.user_id = r.user_id
            WHERE r.project_id = b.project_id AND m.workspace_id = b.workspace_id AND r.role = 'reviewer'
          ), '[]'::jsonb),
          reviewer_group_ids = COALESCE((
            SELECT jsonb_agg(r.group_id ORDER BY r.group_id)
            FROM project_group_roles r JOIN workspace_groups g ON g.id = r.group_id
            WHERE r.project_id = b.project_id AND g.workspace_id = b.workspace_id AND r.role = 'reviewer'
          ), '[]'::jsonb)
        WHERE EXISTS (SELECT FROM batch_steps s WHERE s.batch_id = b.id)
          AND NOT EXISTS (SELECT FROM batch_steps s WHERE s.batch_id = b.id AND s.kind IN ('review','acceptance'))
    """)
    op.drop_constraint("ck_batch_steps_role", "batch_steps", type_="check")
    op.drop_column("batch_steps", "allowed_role")


def downgrade() -> None:
    # Project-wide grants cannot represent independent assignments without widening access.
    raise RuntimeError(
        "Restore the pre-upgrade database snapshot together with the old application"
    )

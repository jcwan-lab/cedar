"""Allocate permanent, table-local numbers for records shown in Web lists."""

import sqlalchemy as sa
from alembic import op

revision = "d110_display_ids"
down_revision = "d109_navigator_memory"
branch_labels = None
depends_on = None

TABLES = (
    "users", "workspaces", "workspace_groups",
    "templates", "template_versions", "projects", "batches", "batch_steps",
    "step_attempts", "source_items", "dataset_folders", "datasets",
    "dataset_versions", "version_members", "export_records", "project_export_tasks",
    "background_jobs", "runners", "runner_versions", "models", "model_versions",
    "workflow_tasks",
)


def upgrade() -> None:
    # ADD COLUMN holds the table lock through setup, including sequence initialization.
    for table in TABLES:
        op.add_column(table, sa.Column("display_id", sa.BigInteger(), nullable=True))
        op.execute(f"""
            WITH numbered AS (
                SELECT id, row_number() OVER (ORDER BY created_at, id) AS number
                FROM {table}
            )
            UPDATE {table} AS target SET display_id = numbered.number
            FROM numbered WHERE target.id = numbered.id
        """)
        op.alter_column(table, "display_id", nullable=False)
        op.execute(f"""
            ALTER TABLE {table} ALTER COLUMN display_id
            ADD GENERATED ALWAYS AS IDENTITY (MAXVALUE 9007199254740991)
        """)
        op.execute(f"""
            SELECT setval(pg_get_serial_sequence('{table}', 'display_id'),
                          COALESCE(max(display_id), 0) + 1, false) FROM {table}
        """)
        op.create_unique_constraint(f"uq_{table}_display_id", table, ["display_id"])


def downgrade() -> None:
    for table in reversed(TABLES):
        op.drop_column(table, "display_id")

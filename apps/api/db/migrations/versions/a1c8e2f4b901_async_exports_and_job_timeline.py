"""add background job timeline events, progress fields, and project export tasks

Revision ID: a1c8e2f4b901
Revises: 9f2a4c7d1e8b
Create Date: 2026-12-13 17:05:00.000000
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "a1c8e2f4b901"
down_revision: str | Sequence[str] | None = "9f2a4c7d1e8b"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSON_COL = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")


def upgrade() -> None:
    # 1. Enrich background_jobs with unified timeline metadata
    op.add_column(
        "background_jobs",
        sa.Column("title", sa.String(length=256), nullable=False, server_default=""),
    )
    op.add_column(
        "background_jobs",
        sa.Column("progress_percent", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "background_jobs",
        sa.Column("progress_message", sa.Text(), nullable=False, server_default=""),
    )
    op.add_column(
        "background_jobs",
        sa.Column("result_summary", JSON_COL, nullable=False, server_default=sa.text("'{}'")),
    )

    # 2. Create background_job_events table for unified real-time timeline logs
    op.create_table(
        "background_job_events",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column(
            "job_id",
            sa.Uuid(),
            sa.ForeignKey("background_jobs.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("seq", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("level", sa.String(length=16), nullable=False, server_default="info"),
        sa.Column("stage", sa.String(length=64), nullable=False, server_default="info"),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("progress_percent", sa.Integer(), nullable=True),
        sa.Column("details", JSON_COL, nullable=False, server_default=sa.text("'{}'")),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint(
            "level IN ('info', 'progress', 'success', 'warning', 'error')",
            name="ck_background_job_events_level",
        ),
    )
    op.create_index("ix_background_job_events_job_id", "background_job_events", ["job_id"])
    op.create_index("ix_background_job_events_job_seq", "background_job_events", ["job_id", "seq"])

    # 3. Allow 'running' status and error_message on export_records
    op.drop_constraint("ck_export_records_status", "export_records", type_="check")
    op.create_check_constraint(
        "ck_export_records_status",
        "export_records",
        "status IN ('pending', 'running', 'ready', 'failed')",
    )
    op.add_column(
        "export_records",
        sa.Column("error_message", sa.Text(), nullable=True),
    )

    # 4. Create project_export_tasks table for async project download & migrate tasks
    op.create_table(
        "project_export_tasks",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column(
            "workspace_id",
            sa.Uuid(),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "project_id",
            sa.Uuid(),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "created_by",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("mode", sa.String(length=16), nullable=False, server_default="download"),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="pending"),
        sa.Column(
            "batch_id",
            sa.Uuid(),
            sa.ForeignKey("batches.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("status_filter", sa.String(length=32), nullable=False, server_default="all"),
        sa.Column("search_query", sa.String(length=256), nullable=True),
        sa.Column("export_format", sa.String(length=32), nullable=True),
        sa.Column(
            "target_dataset_id",
            sa.Uuid(),
            sa.ForeignKey("datasets.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("filename", sa.String(length=256), nullable=True),
        sa.Column("row_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("artifact_storage_key", sa.String(length=512), nullable=True),
        sa.Column("artifact_digest", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column(
            "job_id",
            sa.Uuid(),
            sa.ForeignKey("background_jobs.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint("mode IN ('download', 'migrate')", name="ck_project_export_tasks_mode"),
        sa.CheckConstraint(
            "status IN ('pending', 'running', 'ready', 'failed')",
            name="ck_project_export_tasks_status",
        ),
    )
    op.create_index("ix_project_export_tasks_workspace_id", "project_export_tasks", ["workspace_id"])
    op.create_index("ix_project_export_tasks_project_id", "project_export_tasks", ["project_id"])
    op.create_index("ix_project_export_tasks_job_id", "project_export_tasks", ["job_id"])
    op.create_index(
        "ix_project_export_tasks_ws_proj_created",
        "project_export_tasks",
        ["workspace_id", "project_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_project_export_tasks_ws_proj_created", table_name="project_export_tasks")
    op.drop_index("ix_project_export_tasks_job_id", table_name="project_export_tasks")
    op.drop_index("ix_project_export_tasks_project_id", table_name="project_export_tasks")
    op.drop_index("ix_project_export_tasks_workspace_id", table_name="project_export_tasks")
    op.drop_table("project_export_tasks")

    op.drop_column("export_records", "error_message")
    op.drop_constraint("ck_export_records_status", "export_records", type_="check")
    op.create_check_constraint(
        "ck_export_records_status",
        "export_records",
        "status IN ('pending', 'ready', 'failed')",
    )

    op.drop_index("ix_background_job_events_job_seq", table_name="background_job_events")
    op.drop_index("ix_background_job_events_job_id", table_name="background_job_events")
    op.drop_table("background_job_events")

    op.drop_column("background_jobs", "result_summary")
    op.drop_column("background_jobs", "progress_message")
    op.drop_column("background_jobs", "progress_percent")
    op.drop_column("background_jobs", "title")

"""Split workflow tasks and attempts from evaluation-specific inputs, preserving UUIDs."""

from alembic import op
import sqlalchemy as sa

revision = "d102_workflow_tasks"
down_revision = "d101_dataset_draft_reviews"
branch_labels = None
depends_on = None

_RESULTS = ("evaluation_metrics", "evaluation_predictions")
_INDEXES = {
    "ix_eval_runs_ws_status": "ix_workflow_tasks_ws_status",
    "ix_evaluation_runs_workspace_id": "ix_workflow_tasks_workspace_id",
    "ix_evaluation_runs_runner_version_id": "ix_workflow_tasks_runner_version_id",
    "ix_evaluation_attempts_workspace_id": "ix_workflow_attempts_workspace_id",
    "ix_evaluation_attempts_run_id": "ix_workflow_attempts_task_id",
}


def _rename_constraints(reverse: bool = False) -> None:
    for old, new in _INDEXES.items():
        source, target = (new, old) if reverse else (old, new)
        op.execute(f"ALTER INDEX {source} RENAME TO {target}")
    for old, new in (
        ("uq_eval_attempts_run_num", "uq_workflow_attempts_task_num"),
        ("uq_eval_attempts_argo_name", "uq_workflow_attempts_argo_name"),
    ):
        source, target = (new, old) if reverse else (old, new)
        op.execute(f"ALTER TABLE workflow_attempts RENAME CONSTRAINT {source} TO {target}")


def upgrade() -> None:
    # PostgreSQL follows table renames in existing foreign keys. Change only the
    # relationships whose targets or key columns actually change.
    op.rename_table("evaluation_runs", "workflow_tasks")
    op.rename_table("evaluation_attempts", "workflow_attempts")
    op.alter_column("workflow_attempts", "run_id", new_column_name="task_id")
    _rename_constraints()
    op.add_column("workflow_tasks", sa.Column("type", sa.String(32), nullable=False, server_default="evaluation"))
    op.alter_column("workflow_tasks", "type", server_default=None)
    op.create_check_constraint("ck_workflow_tasks_type", "workflow_tasks", "type IN ('evaluation', 'general')")
    op.create_unique_constraint("uq_workflow_tasks_id_type", "workflow_tasks", ["id", "type"])
    op.create_unique_constraint("uq_workflow_tasks_id_workspace", "workflow_tasks", ["id", "workspace_id"])
    op.create_table(
        "evaluation_tasks",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("task_type", sa.String(32), nullable=False, server_default="evaluation"),
        sa.Column("dataset_version_id", sa.Uuid(), sa.ForeignKey("dataset_versions.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("model_version_id", sa.Uuid(), sa.ForeignKey("model_versions.id", ondelete="RESTRICT"), nullable=False),
        sa.ForeignKeyConstraint(
            ["id", "task_type"], ["workflow_tasks.id", "workflow_tasks.type"],
            name="fk_evaluation_tasks_type", ondelete="CASCADE",
        ),
        sa.CheckConstraint("task_type = 'evaluation'", name="ck_evaluation_tasks_type"),
    )
    op.execute("""
        INSERT INTO evaluation_tasks (id, dataset_version_id, model_version_id)
        SELECT id, dataset_version_id, model_version_id FROM workflow_tasks
    """)
    for column in ("dataset_version_id", "model_version_id"):
        op.create_index(f"ix_evaluation_tasks_{column}", "evaluation_tasks", [column])
        op.drop_column("workflow_tasks", column)

    op.drop_constraint("evaluation_attempts_run_id_fkey", "workflow_attempts")
    op.create_foreign_key(
        "fk_workflow_attempts_task", "workflow_attempts", "workflow_tasks",
        ["task_id", "workspace_id"], ["id", "workspace_id"], ondelete="CASCADE",
    )
    op.create_unique_constraint("uq_workflow_attempts_task_id", "workflow_attempts", ["task_id", "id"])
    op.create_foreign_key(
        "fk_workflow_tasks_latest", "workflow_tasks", "workflow_attempts",
        ["id", "latest_attempt_id"], ["task_id", "id"], deferrable=True, initially="DEFERRED",
    )
    for table in _RESULTS:
        op.drop_constraint(f"{table}_run_id_fkey", table)
        op.drop_constraint(f"{table}_attempt_id_fkey", table)
        op.create_foreign_key(f"{table}_run_id_fkey", table, "evaluation_tasks", ["run_id"], ["id"], ondelete="CASCADE")
        op.create_foreign_key(
            f"fk_{table}_task_attempt", table, "workflow_attempts",
            ["run_id", "attempt_id"], ["task_id", "id"], ondelete="CASCADE",
        )


def downgrade() -> None:
    # The previous schema cannot represent a general task. Never discard one.
    op.execute("LOCK TABLE workflow_tasks, evaluation_tasks, workflow_attempts IN ACCESS EXCLUSIVE MODE")
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (
                SELECT 1 FROM workflow_tasks t LEFT JOIN evaluation_tasks e ON e.id = t.id
                WHERE t.type <> 'evaluation' OR e.id IS NULL
            ) THEN
                RAISE EXCEPTION 'Cannot downgrade: tasks without evaluation inputs exist';
            END IF;
        END $$
    """)
    op.drop_constraint("fk_workflow_tasks_latest", "workflow_tasks")
    for table in _RESULTS:
        op.drop_constraint(f"fk_{table}_task_attempt", table)
        op.drop_constraint(f"{table}_run_id_fkey", table)
        op.create_foreign_key(f"{table}_run_id_fkey", table, "workflow_tasks", ["run_id"], ["id"], ondelete="CASCADE")
        op.create_foreign_key(
            f"{table}_attempt_id_fkey", table, "workflow_attempts", ["attempt_id"], ["id"], ondelete="CASCADE",
        )
    op.drop_constraint("uq_workflow_attempts_task_id", "workflow_attempts")
    op.drop_constraint("fk_workflow_attempts_task", "workflow_attempts")
    op.create_foreign_key(
        "evaluation_attempts_run_id_fkey", "workflow_attempts", "workflow_tasks",
        ["task_id"], ["id"], ondelete="CASCADE",
    )
    for column in ("dataset_version_id", "model_version_id"):
        op.add_column("workflow_tasks", sa.Column(column, sa.Uuid()))
    op.execute("""
        UPDATE workflow_tasks t SET dataset_version_id = e.dataset_version_id, model_version_id = e.model_version_id
        FROM evaluation_tasks e WHERE t.id = e.id
    """)
    for column, target in (("dataset_version_id", "dataset_versions"), ("model_version_id", "model_versions")):
        op.alter_column("workflow_tasks", column, nullable=False)
        op.create_foreign_key(f"evaluation_runs_{column}_fkey", "workflow_tasks", target, [column], ["id"], ondelete="RESTRICT")
        op.create_index(f"ix_evaluation_runs_{column}", "workflow_tasks", [column])
    op.drop_table("evaluation_tasks")
    op.drop_constraint("uq_workflow_tasks_id_workspace", "workflow_tasks")
    op.drop_constraint("uq_workflow_tasks_id_type", "workflow_tasks")
    op.drop_column("workflow_tasks", "type")
    _rename_constraints(reverse=True)
    op.alter_column("workflow_attempts", "task_id", new_column_name="run_id")
    op.rename_table("workflow_attempts", "evaluation_attempts")
    op.rename_table("workflow_tasks", "evaluation_runs")

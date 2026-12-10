"""Argo Pipeline DAG snapshot builder and live trigger helpers for WebSocket real-time rendering."""

from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from apps.api.core.errors import EvaluationError
from apps.api.db.models.datasets import Dataset, DatasetVersion
from apps.api.db.models.evaluation import EvaluationAttempt, EvaluationRun, RunnerVersion
from apps.api.enums.evaluation import EvaluationErrorCode, EvaluationRunStatus
from apps.api.schemas.evaluation import (
    ArgoPipelineNodeResponse,
    ArgoPipelineSnapshotResponse,
    EvaluationAlertResponse,
    EvaluationRunResponse,
)
from apps.api.services.datasets.folders import assert_folder_access
from apps.api.services.evaluation.reconcile import reconcile_evaluation_attempt, submit_evaluation_attempt
from apps.api.services.evaluation.runs import to_run_response

TERMINAL_STATUSES = {
    EvaluationRunStatus.SUCCEEDED.value,
    EvaluationRunStatus.FAILED.value,
    EvaluationRunStatus.CANCELLED.value,
}


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def extract_dag_skeleton(spec: dict[str, Any]) -> list[dict[str, Any]]:
    """Extract ordered DAG nodes and dependencies from an Argo WorkflowTemplate spec."""
    templates = (spec.get("spec") or {}).get("templates") or []
    if not isinstance(templates, list):
        return []

    # First look for an explicit Argo DAG template with dag.tasks
    for tpl in templates:
        if isinstance(tpl, dict) and isinstance(tpl.get("dag"), dict):
            tasks = tpl["dag"].get("tasks")
            if isinstance(tasks, list) and tasks:
                nodes: list[dict[str, Any]] = []
                for task in tasks:
                    if not isinstance(task, dict) or not task.get("name"):
                        continue
                    tname = str(task["name"])
                    deps = [str(d) for d in (task.get("dependencies") or [])]
                    nodes.append({"id": tname, "name": tname, "dependencies": deps})
                if nodes:
                    return nodes

    # Fallback: chain container templates in declaration order (e.g. prepare -> predict -> score)
    nodes = []
    prev_name: str | None = None
    for tpl in templates:
        if not isinstance(tpl, dict) or not tpl.get("name"):
            continue
        tname = str(tpl["name"])
        deps = [prev_name] if prev_name is not None else []
        nodes.append({"id": tname, "name": tname, "dependencies": deps})
        prev_name = tname
    return nodes


def build_pipeline_snapshot(
    db: Session,
    *,
    workspace_id: UUID,
    user_id: UUID,
    run_id: UUID,
    attempt_id: UUID | None = None,
    event_type: str = "pipeline_snapshot",
) -> ArgoPipelineSnapshotResponse:
    """Build live Argo DAG snapshot for a run attempt after re-checking dataset folder access (A3)."""
    row = db.execute(
        select(EvaluationRun, DatasetVersion, Dataset, RunnerVersion)
        .join(DatasetVersion, DatasetVersion.id == EvaluationRun.dataset_version_id)
        .join(Dataset, Dataset.id == DatasetVersion.dataset_id)
        .join(RunnerVersion, RunnerVersion.id == EvaluationRun.runner_version_id)
        .where(EvaluationRun.id == run_id, EvaluationRun.workspace_id == workspace_id)
    ).one_or_none()
    if row is None:
        raise EvaluationError(404, EvaluationErrorCode.RUN_NOT_FOUND, "Evaluation run not found")
    run, ds_ver, ds, runner_ver = row
    assert_folder_access(db, workspace_id, user_id, ds.folder_id)

    target_attempt_id = attempt_id or run.latest_attempt_id
    attempt = db.scalar(
        select(EvaluationAttempt).where(
            EvaluationAttempt.id == target_attempt_id,
            EvaluationAttempt.run_id == run.id,
        )
    )
    if attempt is None:
        raise EvaluationError(404, EvaluationErrorCode.ATTEMPT_NOT_FOUND, "Evaluation attempt not found")

    skeleton = extract_dag_skeleton(runner_ver.workflow_template_spec)
    diag_by_name: dict[str, dict[str, Any]] = {}
    for d in attempt.node_diagnostics or []:
        if isinstance(d, dict):
            key = str(d.get("node") or d.get("id") or "")
            if key:
                diag_by_name[key] = d

    nodes: list[ArgoPipelineNodeResponse] = []
    seen: set[str] = set()
    for base in skeleton:
        name = base["name"]
        seen.add(name)
        diag = diag_by_name.get(name) or {}
        phase = str(diag.get("phase") or ("Pending" if attempt.status not in TERMINAL_STATUSES else attempt.argo_phase or "Pending"))
        deps = list(diag.get("dependencies") or base["dependencies"])
        nodes.append(
            ArgoPipelineNodeResponse(
                id=str(diag.get("id") or base["id"]),
                name=name,
                phase=phase,
                dependencies=deps,
                message=str(diag.get("message") or ""),
                started_at=diag.get("started_at"),
                finished_at=diag.get("finished_at"),
            )
        )

    for key, diag in diag_by_name.items():
        if key in seen:
            continue
        nodes.append(
            ArgoPipelineNodeResponse(
                id=str(diag.get("id") or key),
                name=key,
                phase=str(diag.get("phase") or "Pending"),
                dependencies=list(diag.get("dependencies") or []),
                message=str(diag.get("message") or ""),
                started_at=diag.get("started_at"),
                finished_at=diag.get("finished_at"),
            )
        )

    snap = run.request_snapshot or {}
    return ArgoPipelineSnapshotResponse(
        type=event_type,
        run_id=run.id,
        attempt_id=attempt.id,
        attempt_number=attempt.attempt_number,
        status=EvaluationRunStatus(attempt.status),
        dataset_name=ds.name,
        dataset_version_label=f"v{ds_ver.version_number}",
        manifest_digest=ds_ver.manifest_digest,
        model_label=f"{snap.get('model_name', 'Model')} · {snap.get('model_version_label', '')}",
        runner_label=f"{snap.get('runner_name', 'Runner')} v{snap.get('runner_version', runner_ver.version)}",
        argo_namespace=attempt.argo_namespace,
        argo_workflow_name=attempt.argo_workflow_name,
        argo_workflow_uid=attempt.argo_workflow_uid,
        argo_phase=attempt.argo_phase,
        is_terminal=attempt.status in TERMINAL_STATUSES,
        nodes=nodes,
        alerts=[EvaluationAlertResponse(**a) for a in (attempt.alerts or [])],
        updated_at=run.updated_at or _utcnow(),
    )


def trigger_evaluation_run(
    db: Session,
    *,
    workspace_id: UUID,
    user_id: UUID,
    run_id: UUID,
) -> EvaluationRunResponse:
    """Action button trigger: submit a queued attempt to Argo immediately or reconcile an active one."""
    row = db.execute(
        select(EvaluationRun, DatasetVersion, Dataset)
        .join(DatasetVersion, DatasetVersion.id == EvaluationRun.dataset_version_id)
        .join(Dataset, Dataset.id == DatasetVersion.dataset_id)
        .where(EvaluationRun.id == run_id, EvaluationRun.workspace_id == workspace_id)
    ).one_or_none()
    if row is None:
        raise EvaluationError(404, EvaluationErrorCode.RUN_NOT_FOUND, "Evaluation run not found")
    run, _ds_ver, ds = row
    assert_folder_access(db, workspace_id, user_id, ds.folder_id)

    attempt = db.get(EvaluationAttempt, run.latest_attempt_id) if run.latest_attempt_id else None
    if attempt is None:
        raise EvaluationError(404, EvaluationErrorCode.ATTEMPT_NOT_FOUND, "Evaluation attempt not found")

    if attempt.status == EvaluationRunStatus.QUEUED.value:
        submit_evaluation_attempt(db, attempt.id)
    elif attempt.status not in TERMINAL_STATUSES:
        reconcile_evaluation_attempt(db, attempt.id)

    refreshed = db.get(EvaluationRun, run.id)
    assert refreshed is not None
    return to_run_response(db, refreshed)

"""Argo Pipeline DAG snapshot builder and live trigger helpers for WebSocket real-time rendering."""

from datetime import datetime, timezone
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from apps.api.core.argo import HttpArgoClient, get_argo_client
from apps.api.core.errors import EvaluationError
from apps.api.core.storage import get_object_storage
from apps.api.db.models.datasets import Dataset, DatasetVersion
from apps.api.db.models.runner import RunnerVersion, WorkflowAttempt
from apps.api.db.models.evaluation import EvaluationTask
from apps.api.enums.evaluation import EvaluationErrorCode, EvaluationRunStatus
from apps.api.schemas.evaluation import (
    ArgoNodeLogsResponse,
    ArgoPipelineNodeResponse,
    ArgoPipelineSnapshotResponse,
    ArgoWorkflowYamlResponse,
    EvaluationAlertResponse,
    EvaluationRunResponse,
)
from apps.api.services.datasets.folders import assert_folder_access
from apps.api.services.evaluation.reconcile import reconcile_evaluation_attempt, submit_evaluation_attempt
from apps.api.services.evaluation.runs import to_run_response
from packages.contracts.evaluation import build_argo_workflow_manifest, build_deterministic_workflow_name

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
        select(EvaluationTask, DatasetVersion, Dataset, RunnerVersion)
        .join(DatasetVersion, DatasetVersion.id == EvaluationTask.dataset_version_id)
        .join(Dataset, Dataset.id == DatasetVersion.dataset_id)
        .join(RunnerVersion, RunnerVersion.id == EvaluationTask.runner_version_id)
        .where(EvaluationTask.id == run_id, EvaluationTask.workspace_id == workspace_id)
    ).one_or_none()
    if row is None:
        raise EvaluationError(404, EvaluationErrorCode.RUN_NOT_FOUND, "Evaluation run not found")
    run, ds_ver, ds, runner_ver = row
    assert_folder_access(db, workspace_id, user_id, ds.folder_id)

    target_attempt_id = attempt_id or run.latest_attempt_id
    attempt = db.scalar(
        select(WorkflowAttempt).where(
            WorkflowAttempt.id == target_attempt_id,
            WorkflowAttempt.task_id == run.id,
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
        select(EvaluationTask, DatasetVersion, Dataset)
        .join(DatasetVersion, DatasetVersion.id == EvaluationTask.dataset_version_id)
        .join(Dataset, Dataset.id == DatasetVersion.dataset_id)
        .where(EvaluationTask.id == run_id, EvaluationTask.workspace_id == workspace_id)
    ).one_or_none()
    if row is None:
        raise EvaluationError(404, EvaluationErrorCode.RUN_NOT_FOUND, "Evaluation run not found")
    run, _ds_ver, ds = row
    assert_folder_access(db, workspace_id, user_id, ds.folder_id)

    attempt = db.get(WorkflowAttempt, run.latest_attempt_id) if run.latest_attempt_id else None
    if attempt is None:
        raise EvaluationError(404, EvaluationErrorCode.ATTEMPT_NOT_FOUND, "Evaluation attempt not found")

    if attempt.status == EvaluationRunStatus.QUEUED.value:
        submit_evaluation_attempt(db, attempt.id)
    elif attempt.status not in TERMINAL_STATUSES:
        reconcile_evaluation_attempt(db, attempt.id)

    refreshed = db.get(EvaluationTask, run.id)
    assert refreshed is not None
    return to_run_response(db, refreshed)


def _yaml_scalar(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    text = str(value)
    if text == "" or any(ch in text for ch in (":", "#", "\n", "{", "}", "[", "]", ",", "&", "*", "!", "|", ">", "'", '"', "%", "@", "`")) or text.strip() != text:
        escaped = text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
        return f'"{escaped}"'
    return text


def _to_yaml(obj: Any, indent: int = 0) -> str:
    pad = " " * indent
    if isinstance(obj, dict):
        if not obj:
            return "{}"
        lines: list[str] = []
        for k, v in obj.items():
            key_str = _yaml_scalar(k)
            if isinstance(v, (dict, list)) and v:
                lines.append(f"{pad}{key_str}:")
                lines.append(_to_yaml(v, indent + 2))
            else:
                lines.append(f"{pad}{key_str}: {_yaml_scalar(v)}")
        return "\n".join(lines)
    if isinstance(obj, list):
        if not obj:
            return "[]"
        lines = []
        for item in obj:
            if isinstance(item, dict) and item:
                first = True
                for k, v in item.items():
                    prefix = f"{pad}- " if first else f"{pad}  "
                    first = False
                    key_str = _yaml_scalar(k)
                    if isinstance(v, (dict, list)) and v:
                        lines.append(f"{prefix}{key_str}:")
                        lines.append(_to_yaml(v, indent + 4))
                    else:
                        lines.append(f"{prefix}{key_str}: {_yaml_scalar(v)}")
            elif isinstance(item, list) and item:
                lines.append(f"{pad}-")
                lines.append(_to_yaml(item, indent + 2))
            else:
                lines.append(f"{pad}- {_yaml_scalar(item)}")
        return "\n".join(lines)
    return f"{pad}{_yaml_scalar(obj)}"


def _load_run_context(
    db: Session,
    *,
    workspace_id: UUID,
    user_id: UUID,
    run_id: UUID,
    attempt_id: UUID | None = None,
) -> tuple[EvaluationTask, DatasetVersion, Dataset, RunnerVersion, WorkflowAttempt]:
    row = db.execute(
        select(EvaluationTask, DatasetVersion, Dataset, RunnerVersion)
        .join(DatasetVersion, DatasetVersion.id == EvaluationTask.dataset_version_id)
        .join(Dataset, Dataset.id == DatasetVersion.dataset_id)
        .join(RunnerVersion, RunnerVersion.id == EvaluationTask.runner_version_id)
        .where(EvaluationTask.id == run_id, EvaluationTask.workspace_id == workspace_id)
    ).one_or_none()
    if row is None:
        raise EvaluationError(404, EvaluationErrorCode.RUN_NOT_FOUND, "Evaluation run not found")
    run, ds_ver, ds, runner_ver = row
    assert_folder_access(db, workspace_id, user_id, ds.folder_id)

    target_attempt_id = attempt_id or run.latest_attempt_id
    attempt = db.scalar(
        select(WorkflowAttempt).where(
            WorkflowAttempt.id == target_attempt_id,
            WorkflowAttempt.task_id == run.id,
        )
    )
    if attempt is None:
        raise EvaluationError(404, EvaluationErrorCode.ATTEMPT_NOT_FOUND, "Evaluation attempt not found")
    return run, ds_ver, ds, runner_ver, attempt


def get_workflow_yaml(
    db: Session,
    *,
    workspace_id: UUID,
    user_id: UUID,
    run_id: UUID,
    attempt_id: UUID | None = None,
) -> ArgoWorkflowYamlResponse:
    """Assemble and return the full Argo Workflow YAML manifest for this evaluation attempt."""
    run, _ds_ver, _ds, runner_ver, attempt = _load_run_context(
        db, workspace_id=workspace_id, user_id=user_id, run_id=run_id, attempt_id=attempt_id
    )
    storage = get_object_storage()
    run_manifest_uri = f"s3://{storage.bucket}/{attempt.run_manifest_storage_key}"
    output_prefix_uri = f"s3://{storage.bucket}/{attempt.output_prefix}"
    manifest = build_argo_workflow_manifest(
        workflow_name=attempt.argo_workflow_name,
        namespace=attempt.argo_namespace,
        workflow_template_name=runner_ver.workflow_template_name,
        run_id=run.id,
        attempt_id=attempt.id,
        run_manifest_uri=run_manifest_uri,
        output_prefix=output_prefix_uri,
        declared_inputs=dict(run.inputs or {}),
    )
    spec_section = dict(manifest.get("spec") or {})
    tpl_spec = dict(runner_ver.workflow_template_spec or {}).get("spec") or {}
    if isinstance(tpl_spec, dict) and tpl_spec.get("templates"):
        spec_section["templates"] = tpl_spec["templates"]
    manifest["spec"] = spec_section
    manifest["status"] = {
        "phase": attempt.argo_phase or attempt.status,
        "startedAt": attempt.started_at.isoformat() if attempt.started_at else None,
        "finishedAt": attempt.finished_at.isoformat() if attempt.finished_at else None,
        "attemptNumber": attempt.attempt_number,
    }
    snap = run.request_snapshot or {}
    runner_label = f"{snap.get('runner_name', 'Runner')} v{snap.get('runner_version', runner_ver.version)}"
    return ArgoWorkflowYamlResponse(
        run_id=run.id,
        attempt_id=attempt.id,
        attempt_number=attempt.attempt_number,
        workflow_name=attempt.argo_workflow_name,
        namespace=attempt.argo_namespace,
        runner_label=runner_label,
        spec_digest=runner_ver.spec_digest,
        yaml=_to_yaml(manifest),
    )


def get_node_logs(
    db: Session,
    *,
    workspace_id: UUID,
    user_id: UUID,
    run_id: UUID,
    node_name: str,
    attempt_id: UUID | None = None,
) -> ArgoNodeLogsResponse:
    """Return native-Argo-style node summary, inputs/outputs, container manifest, and execution logs."""
    run, ds_ver, ds, runner_ver, attempt = _load_run_context(
        db, workspace_id=workspace_id, user_id=user_id, run_id=run_id, attempt_id=attempt_id
    )
    templates = (runner_ver.workflow_template_spec or {}).get("spec", {}).get("templates") or []
    tpl_match: dict[str, Any] = {}
    for tpl in templates:
        if isinstance(tpl, dict) and str(tpl.get("name") or "") == node_name:
            tpl_match = tpl
            break

    diag: dict[str, Any] = {}
    for d in attempt.node_diagnostics or []:
        if isinstance(d, dict) and str(d.get("node") or d.get("id") or "") == node_name:
            diag = d
            break

    container = tpl_match.get("container") if isinstance(tpl_match.get("container"), dict) else {}
    image = str(container.get("image")) if container.get("image") else None
    command = [str(c) for c in (container.get("command") or container.get("args") or [])]

    phase = str(diag.get("phase") or attempt.argo_phase or "Pending")
    message = str(diag.get("message") or "")
    started_at = diag.get("started_at") or (attempt.started_at.isoformat() if attempt.started_at else None)
    finished_at = diag.get("finished_at") or (attempt.finished_at.isoformat() if attempt.finished_at else None)
    pod_name = str(diag.get("pod_name") or f"{attempt.argo_workflow_name}-{node_name}")
    live_pod_name = (
        str(diag["id"])
        if isinstance(diag.get("id"), str) and str(diag["id"]).startswith(attempt.argo_workflow_name)
        else pod_name
    )

    live_logs: list[str] = []
    if attempt.argo_workflow_uid:
        argo = get_argo_client()
        if hasattr(argo, "get_pod_logs"):
            try:
                live_logs = argo.get_pod_logs(
                    attempt.argo_namespace,
                    attempt.argo_workflow_name,
                    live_pod_name,
                    container="main",
                )
            except Exception:
                live_logs = []

    raw_logs = diag.get("logs")
    if live_logs:
        logs = [str(line) for line in live_logs]
    elif isinstance(raw_logs, list) and raw_logs:
        logs = [str(line) for line in raw_logs]
    else:
        ts_start = started_at or _utcnow().isoformat()
        ts_end = finished_at or ts_start
        logs = [
            f"{ts_start} [argo-executor] Starting pod {attempt.argo_namespace}/{pod_name} (container=main)",
            f"{ts_start} [argo-executor] Template={runner_ver.workflow_template_name} node={node_name} image={image or 'cedar/runner:default'}",
            f"{ts_start} [cedar-eval] Dataset={ds.name} v{ds_ver.version_number} manifest={ds_ver.manifest_digest[:16]}",
            f"{ts_start} [cedar-eval] Parameters={dict(run.inputs or {})}",
        ]
        if message:
            logs.append(f"{ts_end} [{node_name}] {message}")
        logs.append(f"{ts_end} [argo-executor] Node '{node_name}' finished with phase={phase}")

    node_manifest = tpl_match or {
        "name": node_name,
        "container": {"image": image or "cedar/runner:default", "command": command},
    }
    return ArgoNodeLogsResponse(
        run_id=run.id,
        attempt_id=attempt.id,
        node_id=str(diag.get("id") or node_name),
        node_name=node_name,
        pod_name=pod_name,
        container_name="main",
        phase=phase,
        image=image,
        command=command,
        message=message,
        started_at=started_at,
        finished_at=finished_at,
        inputs={
            "dataset_version": f"{ds.name} v{ds_ver.version_number}",
            "manifest_digest": ds_ver.manifest_digest,
            **(dict(run.inputs or {})),
        },
        outputs={
            "phase": phase,
            "message": message or "Completed",
            "outputs_manifest_digest": attempt.outputs_manifest_digest,
        },
        node_yaml=_to_yaml(node_manifest),
        logs=logs,
    )


def retry_evaluation_node(
    db: Session,
    *,
    workspace_id: UUID,
    actor_user_id: UUID,
    run_id: UUID,
    node_name: str,
    restart_successful: bool = True,
    node_field_selector: str | None = None,
    parameters: dict[str, Any] | None = None,
) -> ArgoPipelineSnapshotResponse:
    """Retry a workflow from a specific Argo node with optional parameter overrides (native Argo UI semantics)."""
    run, _ds_ver, _ds, _runner_ver, prev_attempt = _load_run_context(
        db, workspace_id=workspace_id, user_id=actor_user_id, run_id=run_id
    )
    now = _utcnow()
    merged_inputs = dict(run.inputs or {})
    if parameters:
        merged_inputs.update(parameters)
        run.inputs = merged_inputs

    selector = node_field_selector or f"name={node_name}"
    argo = get_argo_client()
    if isinstance(argo, HttpArgoClient) and prev_attempt.argo_workflow_uid:
        retried_state = argo.retry_workflow(
            prev_attempt.argo_namespace,
            prev_attempt.argo_workflow_name,
            restart_successful=restart_successful,
            node_field_selector=selector,
            parameters=parameters,
        )
        if retried_state is not None:
            prev_attempt.argo_workflow_uid = retried_state.uid or prev_attempt.argo_workflow_uid
            prev_attempt.argo_phase = retried_state.phase
            prev_attempt.node_diagnostics = retried_state.node_diagnostics
            prev_attempt.error_code = None
            prev_attempt.error_message = None
            prev_attempt.finished_at = None
            prev_attempt.status = (
                EvaluationRunStatus.RUNNING.value
                if retried_state.phase == "Running"
                else EvaluationRunStatus.SUBMITTED.value
            )
            run.status = prev_attempt.status
            run.updated_at = now
            db.commit()
            return build_pipeline_snapshot(
                db,
                workspace_id=workspace_id,
                user_id=actor_user_id,
                run_id=run.id,
                attempt_id=prev_attempt.id,
                event_type="pipeline_snapshot",
            )

    prev_max = db.scalar(
        select(func.max(WorkflowAttempt.attempt_number)).where(WorkflowAttempt.task_id == run.id)
    ) or prev_attempt.attempt_number
    next_attempt_num = prev_max + 1
    new_attempt_id = uuid4()
    new_wf_name = build_deterministic_workflow_name(new_attempt_id, next_attempt_num)
    manifest_key = (
        prev_attempt.run_manifest_storage_key
        or f"workspaces/{workspace_id}/evaluations/{run.id}/input.json"
    )
    output_prefix = f"workspaces/{workspace_id}/evaluations/{run.id}/attempt-{next_attempt_num}/"

    new_attempt = WorkflowAttempt(
        id=new_attempt_id,
        workspace_id=workspace_id,
        task_id=run.id,
        attempt_number=next_attempt_num,
        status=EvaluationRunStatus.QUEUED.value,
        argo_namespace=prev_attempt.argo_namespace,
        argo_workflow_name=new_wf_name,
        run_manifest_storage_key=manifest_key,
        output_prefix=output_prefix,
        node_diagnostics=[
            {
                "id": node_name,
                "node": node_name,
                "phase": "Pending",
                "message": f"Retrying from node '{node_name}' (restartSuccessful={restart_successful}, selector={selector})",
            }
        ],
    )
    db.add(new_attempt)
    db.flush()

    run.latest_attempt_id = new_attempt.id
    run.status = EvaluationRunStatus.QUEUED.value
    run.updated_at = now
    db.commit()

    submit_evaluation_attempt(db, new_attempt.id)
    return build_pipeline_snapshot(
        db,
        workspace_id=workspace_id,
        user_id=actor_user_id,
        run_id=run.id,
        attempt_id=new_attempt.id,
        event_type="pipeline_snapshot",
    )

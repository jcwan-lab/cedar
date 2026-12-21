"""Argo Worker submission (A3 pre-submit re-auth + E3 idempotent submit) and reconciliation (E4, E5)."""

from datetime import datetime, timezone
import json
from typing import Any
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from apps.api.core.argo import get_argo_client
from apps.api.core.errors import CedarError
from apps.api.core.storage import get_object_storage
from apps.api.db.models.datasets import Dataset, DatasetVersion, VersionMember
from apps.api.db.models.dialogue import GraphRevision
from apps.api.db.models.runner import RunnerVersion, WorkflowAttempt
from apps.api.db.models.evaluation import (
    EvaluationMetric,
    EvaluationPrediction,
    EvaluationTask,
)
from apps.api.db.models.templates import TemplateVersion
from apps.api.db.models.workflow import AnnotationRevision
from apps.api.enums.evaluation import EvaluationErrorCode, EvaluationRunStatus, MetricDirection
from apps.api.enums.templates import TemplateRendererKey
from apps.api.services.datasets.folders import get_accessible_folder_ids
from packages.contracts.evaluation import (
    build_argo_workflow_manifest,
    canonical_json_sha256,
    validate_evaluation_outputs,
)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def submit_evaluation_attempt(db: Session, attempt_id: UUID) -> WorkflowAttempt | None:
    """Worker submission step: A3 re-auth -> spec drift guard -> E3 deterministic Argo lookup/create."""
    attempt = db.scalar(select(WorkflowAttempt).where(WorkflowAttempt.id == attempt_id).with_for_update())
    if attempt is None:
        return None
    run = db.get(EvaluationTask, attempt.task_id)
    if run is None:
        return None

    terminal = {
        EvaluationRunStatus.SUCCEEDED.value,
        EvaluationRunStatus.FAILED.value,
        EvaluationRunStatus.CANCELLED.value,
        EvaluationRunStatus.CANCELLING.value,
    }
    if attempt.status in terminal:
        return attempt

    # A3: Re-verify test dataset folder access for the requesting user BEFORE submitting to Argo!
    ds_row = db.execute(
        select(DatasetVersion, Dataset)
        .join(Dataset, Dataset.id == DatasetVersion.dataset_id)
        .where(DatasetVersion.id == run.dataset_version_id)
    ).one_or_none()
    if ds_row is None or ds_row[1].folder_id not in get_accessible_folder_ids(db, run.workspace_id, run.requested_by):
        now = _utcnow()
        attempt.status = EvaluationRunStatus.FAILED.value
        attempt.error_code = EvaluationErrorCode.ACCESS_REVOKED.value
        attempt.error_message = "Test dataset folder access was revoked before Argo submission"
        attempt.alerts = [
            {
                "code": EvaluationErrorCode.ACCESS_REVOKED.value,
                "sample_key": None,
                "params": {"dataset_version_id": str(run.dataset_version_id)},
                "message": "Test dataset folder access was revoked before Argo submission",
            }
        ]
        attempt.finished_at = now
        if run.latest_attempt_id == attempt.id:
            run.status = EvaluationRunStatus.FAILED.value
            run.updated_at = now
        db.commit()
        return attempt

    runner_ver = db.get(RunnerVersion, run.runner_version_id)
    if runner_ver is None or runner_ver.spec_digest != run.request_snapshot.get("runner_spec_digest"):
        now = _utcnow()
        attempt.status = EvaluationRunStatus.FAILED.value
        attempt.error_code = EvaluationErrorCode.RUNNER_SPEC_DRIFT.value
        attempt.error_message = "Runner WorkflowTemplate spec digest drifted from frozen run snapshot"
        attempt.finished_at = now
        if run.latest_attempt_id == attempt.id:
            run.status = EvaluationRunStatus.FAILED.value
            run.updated_at = now
        db.commit()
        return attempt

    argo = get_argo_client()
    # E3: Check for existing deterministic Argo Workflow before submitting to prevent duplicates on retry/restart!
    existing = argo.get_workflow(attempt.argo_namespace, attempt.argo_workflow_name)
    if existing is not None:
        lbls = existing.labels or {}
        if lbls.get("cedar.run_id") == str(run.id) and lbls.get("cedar.attempt_id") == str(attempt.id):
            attempt.argo_workflow_uid = existing.uid
            attempt.argo_phase = existing.phase
            attempt.node_diagnostics = existing.node_diagnostics
            if attempt.status == EvaluationRunStatus.QUEUED.value:
                attempt.status = EvaluationRunStatus.SUBMITTED.value
                attempt.started_at = attempt.started_at or _utcnow()
                if run.latest_attempt_id == attempt.id:
                    run.status = EvaluationRunStatus.SUBMITTED.value
                    run.updated_at = _utcnow()
            db.commit()
            return reconcile_evaluation_attempt(db, attempt.id)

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
        declared_inputs=dict(run.inputs),
    )

    state = argo.submit_workflow(attempt.argo_namespace, manifest)
    now = _utcnow()
    attempt.argo_workflow_uid = state.uid
    attempt.argo_phase = state.phase
    attempt.node_diagnostics = state.node_diagnostics
    attempt.status = EvaluationRunStatus.SUBMITTED.value
    attempt.started_at = attempt.started_at or now
    if run.latest_attempt_id == attempt.id:
        run.status = EvaluationRunStatus.SUBMITTED.value
        run.updated_at = now
    db.commit()

    return reconcile_evaluation_attempt(db, attempt.id)


def _collect_and_validate_outputs(
    db: Session,
    run: EvaluationTask,
    attempt: WorkflowAttempt,
) -> None:
    """Validate outputs_manifest.json, metrics.json, predictions.jsonl -> persist E4 alerts or E5 results."""
    storage = get_object_storage()
    prefix = attempt.output_prefix.rstrip("/")
    manifest_key = f"{prefix}/outputs_manifest.json"
    metrics_key = f"{prefix}/metrics.json"
    preds_key = f"{prefix}/predictions.jsonl"

    now = _utcnow()
    try:
        manifest_raw, _ = storage.get_object(manifest_key)
        metrics_raw, _ = storage.get_object(metrics_key)
        preds_raw, _ = storage.get_object(preds_key)
        outputs_manifest = json.loads(manifest_raw.decode("utf-8"))
    except (CedarError, UnicodeDecodeError, ValueError) as exc:
        attempt.status = EvaluationRunStatus.FAILED.value
        attempt.error_code = EvaluationErrorCode.OUTPUTS_INVALID.value
        attempt.error_message = f"Missing or unreadable evaluation outputs: {exc}"
        attempt.alerts = [
            {
                "code": "eval.alert.outputs_missing",
                "sample_key": None,
                "params": {"error": str(exc)},
                "message": f"Missing or unreadable evaluation outputs: {exc}",
            }
        ]
        attempt.finished_at = now
        if run.latest_attempt_id == attempt.id:
            run.status = EvaluationRunStatus.FAILED.value
            run.updated_at = now
        return

    vm_rows = list(
        db.execute(
            select(VersionMember, AnnotationRevision, TemplateVersion)
            .join(AnnotationRevision, AnnotationRevision.id == VersionMember.accepted_revision_id)
            .join(TemplateVersion, TemplateVersion.id == VersionMember.template_version_id)
            .where(VersionMember.version_id == run.dataset_version_id)
        ).all()
    )
    member_by_key: dict[str, tuple[VersionMember, dict[str, Any]]] = {}
    for vm, rev, tv in vm_rows:
        if tv.renderer_key == TemplateRendererKey.DIALOGUE_GRAPH.value:
            g = db.get(GraphRevision, rev.id)
            ref_payload = {"graph": dict(g.graph_snapshot)} if g else dict(rev.payload)
        else:
            ref_payload = dict(rev.payload)
        member_by_key[vm.stable_sample_key] = (vm, ref_payload)

    alerts, parsed_metrics, parsed_predictions = validate_evaluation_outputs(
        expected_sample_keys=set(member_by_key.keys()),
        outputs_manifest=outputs_manifest,
        metrics_raw=metrics_raw,
        predictions_raw=preds_raw,
    )

    attempt.outputs_manifest_digest = canonical_json_sha256(outputs_manifest)
    attempt.metrics_storage_key = metrics_key
    attempt.predictions_storage_key = preds_key
    attempt.alerts = alerts

    if alerts:
        attempt.status = EvaluationRunStatus.FAILED.value
        attempt.error_code = EvaluationErrorCode.OUTPUTS_INVALID.value
        attempt.error_message = alerts[0]["message"]
        attempt.finished_at = now
        if run.latest_attempt_id == attempt.id:
            run.status = EvaluationRunStatus.FAILED.value
            run.updated_at = now
        return

    # Idempotently replace metrics & predictions for this attempt
    db.execute(delete(EvaluationMetric).where(EvaluationMetric.attempt_id == attempt.id))
    db.execute(delete(EvaluationPrediction).where(EvaluationPrediction.attempt_id == attempt.id))

    for m in parsed_metrics:
        direction = m.get("direction") or MetricDirection.LOWER_IS_BETTER.value
        db.add(
            EvaluationMetric(
                workspace_id=run.workspace_id,
                run_id=run.id,
                attempt_id=attempt.id,
                metric_key=str(m["metric_key"]),
                value=float(m["value"]),
                unit=str(m.get("unit") or ""),
                direction=direction,
                valid_sample_count=int(m.get("valid_sample_count") or len(parsed_predictions)),
                calculator_version=str(m.get("calculator_version") or "1.0.0"),
            )
        )

    for p in parsed_predictions:
        skey = str(p["sample_key"])
        vm, ref_payload = member_by_key[skey]
        pred_val = p.get("prediction")
        pred_dict = pred_val if isinstance(pred_val, dict) else {"value": pred_val}
        db.add(
            EvaluationPrediction(
                workspace_id=run.workspace_id,
                run_id=run.id,
                attempt_id=attempt.id,
                source_item_id=vm.source_item_id,
                stable_sample_key=skey,
                accepted_revision_id=vm.accepted_revision_id,
                reference_payload=ref_payload,
                prediction_payload=pred_dict,
                sample_metrics=dict(p.get("sample_metrics") or {}),
                is_empty_prediction=bool(p.get("is_empty", False)),
            )
        )

    attempt.status = EvaluationRunStatus.SUCCEEDED.value
    attempt.finished_at = now
    if run.latest_attempt_id == attempt.id:
        run.status = EvaluationRunStatus.SUCCEEDED.value
        run.updated_at = now


def reconcile_evaluation_attempt(db: Session, attempt_id: UUID) -> WorkflowAttempt | None:
    """Idempotent Argo reconciliation tolerant of duplicates, out-of-order updates, and TTL workflow cleanup."""
    attempt = db.scalar(select(WorkflowAttempt).where(WorkflowAttempt.id == attempt_id).with_for_update())
    if attempt is None:
        return None
    run = db.get(EvaluationTask, attempt.task_id)
    if run is None:
        return None

    terminal = {
        EvaluationRunStatus.SUCCEEDED.value,
        EvaluationRunStatus.FAILED.value,
        EvaluationRunStatus.CANCELLED.value,
    }
    if attempt.status in terminal:
        return attempt

    if attempt.argo_workflow_uid is None:
        return attempt

    state = get_argo_client().get_workflow(attempt.argo_namespace, attempt.argo_workflow_name)
    now = _utcnow()
    if state is None:
        # Workflow vanished prematurely (e.g. TTL GC) without collected outputs -> mark missing
        attempt.status = EvaluationRunStatus.FAILED.value
        attempt.error_code = EvaluationErrorCode.WORKFLOW_MISSING.value
        attempt.error_message = "Argo Workflow record was removed before completion evidence was collected"
        attempt.finished_at = now
        if run.latest_attempt_id == attempt.id:
            run.status = EvaluationRunStatus.FAILED.value
            run.updated_at = now
        db.commit()
        return attempt

    attempt.argo_phase = state.phase
    attempt.node_diagnostics = state.node_diagnostics

    if state.phase == "Pending":
        attempt.status = EvaluationRunStatus.QUEUED.value
    elif state.phase == "Running":
        attempt.status = EvaluationRunStatus.RUNNING.value
    elif state.phase == "Succeeded":
        # Even if status was 'cancelling', completion won the race -> collect actual results!
        attempt.status = EvaluationRunStatus.COLLECTING.value
        _collect_and_validate_outputs(db, run, attempt)
    elif state.phase in {"Failed", "Error"}:
        attempt.status = EvaluationRunStatus.FAILED.value
        attempt.error_code = "evaluations.workflow_failed"
        attempt.error_message = f"Argo Workflow ended in phase '{state.phase}'"
        attempt.finished_at = now
    elif state.phase == "Stopped":
        attempt.status = EvaluationRunStatus.CANCELLED.value
        attempt.finished_at = now

    if run.latest_attempt_id == attempt.id and attempt.status not in {
        EvaluationRunStatus.SUCCEEDED.value,
        EvaluationRunStatus.FAILED.value,
    }:
        run.status = attempt.status
        run.updated_at = now

    db.commit()
    return attempt


def reconcile_active_evaluations(db: Session, limit: int = 50) -> int:
    """Reconcile all non-terminal submitted evaluation attempts (called by Taskiq Scheduler)."""
    active_ids = list(
        db.scalars(
            select(WorkflowAttempt.id)
            .join(EvaluationTask, EvaluationTask.id == WorkflowAttempt.task_id)
            .where(
                WorkflowAttempt.status.in_(
                    [
                        EvaluationRunStatus.SUBMITTED.value,
                        EvaluationRunStatus.RUNNING.value,
                        EvaluationRunStatus.COLLECTING.value,
                        EvaluationRunStatus.CANCELLING.value,
                    ]
                )
            )
            .order_by(WorkflowAttempt.created_at.asc())
            .limit(limit)
        ).all()
    )
    for aid in active_ids:
        reconcile_evaluation_attempt(db, aid)
    return len(active_ids)

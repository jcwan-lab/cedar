"""Evaluation run queries, structured report drill-down (E5), comparability check, and live A3 folder re-auth."""

from typing import Any, Literal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from apps.api.core.errors import EvaluationError
from apps.api.core.storage import get_object_storage
from apps.api.db.models.datasets import Dataset, DatasetVersion
from apps.api.db.models.evaluation import (
    EvaluationAttempt,
    EvaluationMetric,
    EvaluationPrediction,
    EvaluationRun,
)
from apps.api.enums.evaluation import EvaluationErrorCode, MetricDirection
from apps.api.schemas.evaluation import (
    EvaluationCompareResponse,
    EvaluationMetricResponse,
    EvaluationPredictionResponse,
    EvaluationReportResponse,
    EvaluationRunResponse,
)
from apps.api.services.datasets.folders import assert_folder_access, get_accessible_folder_ids
from apps.api.services.evaluation.runs import to_attempt_response, to_run_response
from packages.contracts.evaluation import canonical_json_sha256
from packages.contracts.i18n import (
    normalize_locale,
    render_localized_alert,
    render_localized_static_report_markdown,
    translate_key,
)


def list_evaluation_runs(
    db: Session,
    *,
    workspace_id: UUID,
    user_id: UUID,
) -> list[EvaluationRunResponse]:
    """List only evaluation runs whose test dataset folder is currently accessible to the user (A3)."""
    visible_folders = get_accessible_folder_ids(db, workspace_id, user_id)
    if not visible_folders:
        return []
    runs = list(
        db.scalars(
            select(EvaluationRun)
            .join(DatasetVersion, DatasetVersion.id == EvaluationRun.dataset_version_id)
            .join(Dataset, Dataset.id == DatasetVersion.dataset_id)
            .where(
                EvaluationRun.workspace_id == workspace_id,
                Dataset.folder_id.in_(visible_folders),
            )
            .order_by(EvaluationRun.created_at.desc())
        ).all()
    )
    return [to_run_response(db, r) for r in runs]


def _load_authorized_run(
    db: Session,
    *,
    workspace_id: UUID,
    user_id: UUID,
    run_id: UUID,
) -> EvaluationRun:
    row = db.execute(
        select(EvaluationRun, DatasetVersion, Dataset)
        .join(DatasetVersion, DatasetVersion.id == EvaluationRun.dataset_version_id)
        .join(Dataset, Dataset.id == DatasetVersion.dataset_id)
        .where(EvaluationRun.id == run_id, EvaluationRun.workspace_id == workspace_id)
    ).one_or_none()
    if row is None:
        raise EvaluationError(404, EvaluationErrorCode.RUN_NOT_FOUND, "Evaluation run not found")
    run, _ver, ds = row
    # A3: Live folder access re-check before returning run status, report, or re-issuing download URLs
    assert_folder_access(db, workspace_id, user_id, ds.folder_id)
    return run


def get_evaluation_run(
    db: Session,
    *,
    workspace_id: UUID,
    user_id: UUID,
    run_id: UUID,
) -> EvaluationRunResponse:
    run = _load_authorized_run(db, workspace_id=workspace_id, user_id=user_id, run_id=run_id)
    return to_run_response(db, run)


def get_evaluation_report(
    db: Session,
    *,
    workspace_id: UUID,
    user_id: UUID,
    run_id: UUID,
    attempt_id: UUID | None = None,
) -> EvaluationReportResponse:
    run = _load_authorized_run(db, workspace_id=workspace_id, user_id=user_id, run_id=run_id)
    target_attempt_id = attempt_id or run.latest_attempt_id
    attempt = db.scalar(
        select(EvaluationAttempt).where(
            EvaluationAttempt.id == target_attempt_id,
            EvaluationAttempt.run_id == run.id,
        )
    )
    if attempt is None:
        raise EvaluationError(404, EvaluationErrorCode.ATTEMPT_NOT_FOUND, "Evaluation attempt not found")

    metrics = list(
        db.scalars(
            select(EvaluationMetric)
            .where(EvaluationMetric.attempt_id == attempt.id)
            .order_by(EvaluationMetric.metric_key.asc())
        ).all()
    )
    predictions = list(
        db.scalars(
            select(EvaluationPrediction)
            .where(EvaluationPrediction.attempt_id == attempt.id)
            .order_by(EvaluationPrediction.stable_sample_key.asc())
        ).all()
    )

    storage = get_object_storage()
    metrics_url = (
        storage.presign_download(attempt.metrics_storage_key).url if attempt.metrics_storage_key else None
    )
    preds_url = (
        storage.presign_download(attempt.predictions_storage_key).url if attempt.predictions_storage_key else None
    )

    return EvaluationReportResponse(
        run=to_run_response(db, run),
        attempt=to_attempt_response(attempt),
        metrics=[
            EvaluationMetricResponse(
                metric_key=m.metric_key,
                value=m.value,
                unit=m.unit,
                direction=MetricDirection(m.direction),
                valid_sample_count=m.valid_sample_count,
                calculator_version=m.calculator_version,
            )
            for m in metrics
        ],
        predictions=[
            EvaluationPredictionResponse(
                source_item_id=p.source_item_id,
                stable_sample_key=p.stable_sample_key,
                accepted_revision_id=p.accepted_revision_id,
                reference_payload=dict(p.reference_payload),
                prediction_payload=dict(p.prediction_payload),
                sample_metrics=dict(p.sample_metrics),
                is_empty_prediction=p.is_empty_prediction,
            )
            for p in predictions
        ],
        metrics_download_url=metrics_url,
        predictions_download_url=preds_url,
    )


def compare_evaluation_runs(
    db: Session,
    *,
    workspace_id: UUID,
    user_id: UUID,
    left_run_id: UUID,
    right_run_id: UUID,
) -> EvaluationCompareResponse:
    left = get_evaluation_report(db, workspace_id=workspace_id, user_id=user_id, run_id=left_run_id)
    right = get_evaluation_report(db, workspace_id=workspace_id, user_id=user_id, run_id=right_run_id)

    diffs: list[str] = []
    if left.run.request_snapshot.get("manifest_digest") != right.run.request_snapshot.get("manifest_digest"):
        diffs.append("manifest_digest differs (different test dataset version or content)")
    if left.run.request_snapshot.get("runner_spec_digest") != right.run.request_snapshot.get("runner_spec_digest"):
        diffs.append("runner_spec_digest differs (different runner version or preprocessing)")
    changed_inputs = sorted(
        key for key in left.run.inputs.keys() | right.run.inputs.keys()
        if key not in left.run.inputs or key not in right.run.inputs
        or canonical_json_sha256(left.run.inputs[key]) != canonical_json_sha256(right.run.inputs[key])
    )
    if changed_inputs:
        diffs.append("runner_inputs differ")
    if {m.metric_key for m in left.metrics} != {m.metric_key for m in right.metrics}:
        diffs.append("metric_keys differ")
    elif {(m.metric_key, m.direction, m.unit, m.calculator_version) for m in left.metrics} != {
        (m.metric_key, m.direction, m.unit, m.calculator_version) for m in right.metrics
    }:
        diffs.append("metric definitions differ")

    return EvaluationCompareResponse(
        comparable=len(diffs) == 0,
        differences=diffs,
        changed_inputs=changed_inputs,
        left=left,
        right=right,
    )


def export_localized_evaluation_report(
    db: Session,
    *,
    workspace_id: UUID,
    user_id: UUID,
    run_id: UUID,
    locale: str = "en",
    export_format: Literal["json", "markdown"] = "json",
    attempt_id: UUID | None = None,
) -> dict[str, Any]:
    """Export static report localized to 'en' or 'zh-CN' while keeping all metrics & user content identical (L1-L3)."""
    report = get_evaluation_report(
        db,
        workspace_id=workspace_id,
        user_id=user_id,
        run_id=run_id,
        attempt_id=attempt_id,
    )
    loc = normalize_locale(locale)
    raw_alerts = [a.model_dump(mode="json") for a in report.attempt.alerts]
    localized_alerts = [render_localized_alert(a, loc) for a in raw_alerts]
    metrics_list = [m.model_dump(mode="json") for m in report.metrics]
    preds_list = [p.model_dump(mode="json") for p in report.predictions]

    markdown = render_localized_static_report_markdown(
        locale=loc,
        run_id=str(report.run.id),
        attempt_number=report.attempt.attempt_number,
        status=report.attempt.status.value,
        request_snapshot=dict(report.run.request_snapshot),
        metrics=metrics_list,
        alerts=raw_alerts,
        predictions=preds_list,
    )
    return {
        "locale": loc,
        "format": export_format,
        "title": translate_key(loc, "report.title"),
        "status_label": translate_key(loc, f"eval.status.{report.attempt.status.value}"),
        "run_id": str(report.run.id),
        "attempt_number": report.attempt.attempt_number,
        "request_snapshot": dict(report.run.request_snapshot),
        "metrics": metrics_list,
        "alerts": localized_alerts,
        "predictions": preds_list,
        "markdown": markdown,
    }

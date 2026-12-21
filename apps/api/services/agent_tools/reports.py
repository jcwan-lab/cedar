"""Read aggregate evidence without materializing prediction payloads or signing downloads."""

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from apps.api.db.models.datasets import VersionMember
from apps.api.db.models.evaluation import EvaluationMetric, EvaluationPrediction, EvaluationTask
from apps.api.db.models.runner import WorkflowAttempt
from apps.api.enums.access import ModuleKey
from apps.api.enums.evaluation import MetricDirection
from apps.api.enums.runner import WorkflowTaskStatus
from apps.api.schemas.agent_tools import CompareRunsInput, InspectAttemptInput, MetricDelta, ReportSummary, RunComparison
from apps.api.schemas.evaluation import EvaluationMetricResponse
from apps.api.services.access import assert_workspace_module_access
from apps.api.services.agent_tools.permissions import has_module
from apps.api.services.evaluation.reports import check_comparability, load_authorized_run, select_attempt

METRIC_LIMIT = 100


@dataclass(frozen=True)
class ReportEvidence:
    task: EvaluationTask
    attempt: WorkflowAttempt
    metrics: list[EvaluationMetricResponse]
    truncated: bool


def _evidence(
    db: Session, user_id: UUID, workspace_id: UUID, task_id: UUID, attempt_id: UUID | None = None,
) -> ReportEvidence:
    task = load_authorized_run(db, workspace_id=workspace_id, user_id=user_id, run_id=task_id)
    attempt = select_attempt(db, task, attempt_id)
    rows = db.scalars(
        select(EvaluationMetric).where(
            EvaluationMetric.workspace_id == workspace_id, EvaluationMetric.run_id == task.id,
            EvaluationMetric.attempt_id == attempt.id,
        ).order_by(EvaluationMetric.metric_key).limit(METRIC_LIMIT + 1)
    ).all()
    return ReportEvidence(
        task=task, attempt=attempt, truncated=len(rows) > METRIC_LIMIT,
        metrics=[EvaluationMetricResponse.model_validate(m) for m in rows[:METRIC_LIMIT]],
    )


def summarize_report(db: Session, *, user_id: UUID, request: InspectAttemptInput) -> ReportSummary:
    ws = request.workspace_id
    assert_workspace_module_access(db, user_id, ws, ModuleKey.EVALUATIONS)
    report = _evidence(db, user_id, ws, request.task_id, request.attempt_id)
    version = report.task.dataset_version_id
    members = VersionMember.version_id == version
    expected = db.scalar(select(func.count(VersionMember.id)).where(members)) or 0
    predicted = anomalies = None
    keys: list[str] = []
    if report.attempt.status == WorkflowTaskStatus.SUCCEEDED:
        # Count only non-empty predictions matching frozen samples. Missing rows also count as anomalies.
        matched = and_(
            EvaluationPrediction.attempt_id == report.attempt.id,
            EvaluationPrediction.run_id == report.task.id,
            EvaluationPrediction.workspace_id == ws,
            EvaluationPrediction.stable_sample_key == VersionMember.stable_sample_key,
            EvaluationPrediction.is_empty_prediction.is_(False),
        )
        missing = (
            select(VersionMember.stable_sample_key).outerjoin(EvaluationPrediction, matched)
            .where(members, EvaluationPrediction.id.is_(None))
        )
        anomalies = db.scalar(select(func.count()).select_from(missing.subquery())) or 0
        predicted = expected - anomalies
        if anomalies:
            keys = list(db.scalars(missing.order_by(VersionMember.stable_sample_key).limit(10)))
    return ReportSummary(
        task_id=report.task.id, attempt_id=report.attempt.id, status=WorkflowTaskStatus(report.attempt.status),
        dataset_version_id=version if has_module(db, user_id, ws, ModuleKey.DATASETS) else None,
        metrics=report.metrics, metrics_truncated=report.truncated, expected_count=expected,
        predicted_count=predicted, coverage=predicted / expected if expected and predicted is not None else None,
        anomaly_count=anomalies, anomaly_keys=keys,
    )


def _delta(left: EvaluationMetricResponse, right: EvaluationMetricResponse) -> MetricDelta:
    delta = right.value - left.value
    improved = delta < 0 if left.direction == MetricDirection.LOWER_IS_BETTER else delta > 0
    return MetricDelta(
        metric_key=left.metric_key, unit=left.unit, direction=left.direction, baseline=left.value,
        candidate=right.value, delta=delta, change="unchanged" if delta == 0 else "improved" if improved else "regressed",
    )


def compare_runs(db: Session, *, user_id: UUID, request: CompareRunsInput) -> RunComparison:
    ws = request.workspace_id
    assert_workspace_module_access(db, user_id, ws, ModuleKey.EVALUATIONS)
    left = _evidence(db, user_id, ws, request.baseline_task_id)
    right = _evidence(db, user_id, ws, request.candidate_task_id)
    checks = check_comparability(left.task, right.task, left.metrics, right.metrics)
    reasons = checks.differences.copy()
    if any(r.attempt.status != WorkflowTaskStatus.SUCCEEDED for r in (left, right)):
        reasons.append("both attempts must have succeeded")
    if left.truncated or right.truncated:
        reasons.append("too many metrics to compare")
    if not left.metrics or not right.metrics or any(m.valid_sample_count <= 0 for m in left.metrics + right.metrics):
        reasons.append("missing metrics or valid samples")
    if any(not r.task.request_snapshot.get(k) for r in (left, right) for k in ("manifest_digest", "runner_spec_digest")):
        reasons.append("missing frozen inputs")
    if not reasons and any(
        a.valid_sample_count != b.valid_sample_count for a, b in zip(left.metrics, right.metrics, strict=True)
    ):
        reasons.append("valid sample counts differ")
    return RunComparison(
        baseline_attempt_id=left.attempt.id, candidate_attempt_id=right.attempt.id,
        comparable=not reasons, differences=reasons, changed_inputs=checks.changed_inputs[:20],
        changed_input_count=len(checks.changed_inputs),
        metrics=[] if reasons else [_delta(a, b) for a, b in zip(left.metrics, right.metrics, strict=True)],
    )

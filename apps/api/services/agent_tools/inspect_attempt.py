"""Shared read-only diagnosis. Only explicitly selected fields cross the tool boundary."""

from uuid import UUID

from sqlalchemy.orm import Session

from apps.api.enums.access import ModuleKey
from apps.api.enums.runner import WorkflowTaskStatus, WorkflowTaskType
from apps.api.enums.evaluation import EvaluationErrorCode, EvaluationRunStatus
from apps.api.schemas.agent_tools import InspectAttemptInput, InspectAttemptResult
from apps.api.schemas.evaluation import EvaluationAttemptResponse
from apps.api.services.access import assert_workspace_module_access
from apps.api.services.evaluation.reports import get_authorized_attempt

MISSING_PREDICTION = "eval.alert.missing_prediction"


def diagnose(attempt: EvaluationAttemptResponse) -> InspectAttemptResult:
    # An invalid output alone does not prove that a particular prediction is missing.
    keys = list(dict.fromkeys(
        alert.sample_key for alert in attempt.alerts
        if alert.code == MISSING_PREDICTION and alert.sample_key
    ))
    return InspectAttemptResult(
        type=WorkflowTaskType.EVALUATION,
        task_id=attempt.run_id, run_id=attempt.run_id,
        attempt_id=attempt.id,
        attempt_number=attempt.attempt_number,
        status=WorkflowTaskStatus(attempt.status),
        argo_phase=attempt.argo_phase,
        error_code=next((code for code in EvaluationErrorCode if code == attempt.error_code), None),
        alert_count=len(attempt.alerts),
        missing_prediction_count=len(keys),
        missing_sample_keys=keys[:10],
        insufficient_evidence=attempt.status == EvaluationRunStatus.FAILED and not keys,
    )


def inspect_attempt(
    db: Session, *, user_id: UUID, request: InspectAttemptInput
) -> InspectAttemptResult:
    """Recheck module and resource access for each authenticated invocation."""
    assert_workspace_module_access(db, user_id, request.workspace_id, ModuleKey.EVALUATIONS)
    attempt = get_authorized_attempt(
        db, workspace_id=request.workspace_id, user_id=user_id,
        run_id=request.task_id, attempt_id=request.attempt_id,
    )
    return diagnose(attempt)

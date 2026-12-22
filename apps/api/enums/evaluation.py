from enum import StrEnum

from apps.api.enums.runner import WorkflowTaskStatus


class RunnerVersionStatus(StrEnum):
    DRAFT = "draft"
    PUBLISHED = "published"


class ModelSourceType(StrEnum):
    MANAGED_SERVICE = "managed_service"
    CONTAINER_IMAGE = "container_image"
    DYNAMIC_ENDPOINT = "dynamic_endpoint"


# Preserve the evaluation API import and schema name.
class EvaluationRunStatus(StrEnum):
    QUEUED = WorkflowTaskStatus.QUEUED.value
    SUBMITTED = WorkflowTaskStatus.SUBMITTED.value
    RUNNING = WorkflowTaskStatus.RUNNING.value
    COLLECTING = WorkflowTaskStatus.COLLECTING.value
    SUCCEEDED = WorkflowTaskStatus.SUCCEEDED.value
    FAILED = WorkflowTaskStatus.FAILED.value
    CANCELLING = WorkflowTaskStatus.CANCELLING.value
    CANCELLED = WorkflowTaskStatus.CANCELLED.value


class MetricDirection(StrEnum):
    LOWER_IS_BETTER = "lower_is_better"
    HIGHER_IS_BETTER = "higher_is_better"


class EvaluationErrorCode(StrEnum):
    RUNNER_NOT_FOUND = "evaluations.runner_not_found"
    RUNNER_VERSION_NOT_FOUND = "evaluations.runner_version_not_found"
    RUNNER_NOT_PUBLISHED = "evaluations.runner_not_published"
    RUNNER_LINT_FAILED = "evaluations.runner_lint_failed"
    RUNNER_SPEC_DRIFT = "evaluations.runner_spec_drift"
    MODEL_NOT_FOUND = "evaluations.model_not_found"
    MODEL_VERSION_INVALID = "evaluations.model_version_invalid"
    DATASET_NOT_TEST = "evaluations.dataset_not_test"
    TEMPLATE_INCOMPATIBLE = "evaluations.template_incompatible"
    INVALID_INPUTS = "evaluations.invalid_inputs"
    RUN_ACTIVE = "evaluations.run_active"
    RUN_NOT_FOUND = "evaluations.run_not_found"
    ATTEMPT_NOT_FOUND = "evaluations.attempt_not_found"
    ACCESS_REVOKED = "evaluations.access_revoked"
    OUTPUTS_INVALID = "evaluations.outputs_invalid"
    WORKFLOW_MISSING = "evaluations.workflow_missing"

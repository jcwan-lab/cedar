export const RUNNER_VERSION_STATUSES = {
  DRAFT: "draft",
  PUBLISHED: "published",
} as const;

export type RunnerVersionStatus =
  (typeof RUNNER_VERSION_STATUSES)[keyof typeof RUNNER_VERSION_STATUSES];

export const MODEL_SOURCE_TYPES = {
  MANAGED_SERVICE: "managed_service",
  CONTAINER_IMAGE: "container_image",
  DYNAMIC_ENDPOINT: "dynamic_endpoint",
} as const;

export type ModelSourceType =
  (typeof MODEL_SOURCE_TYPES)[keyof typeof MODEL_SOURCE_TYPES];

export const EVALUATION_RUN_STATUSES = {
  QUEUED: "queued",
  SUBMITTED: "submitted",
  RUNNING: "running",
  COLLECTING: "collecting",
  SUCCEEDED: "succeeded",
  FAILED: "failed",
  CANCELLING: "cancelling",
  CANCELLED: "cancelled",
} as const;

export type EvaluationRunStatus =
  (typeof EVALUATION_RUN_STATUSES)[keyof typeof EVALUATION_RUN_STATUSES];

export const METRIC_DIRECTIONS = {
  LOWER_IS_BETTER: "lower_is_better",
  HIGHER_IS_BETTER: "higher_is_better",
} as const;

export type MetricDirection =
  (typeof METRIC_DIRECTIONS)[keyof typeof METRIC_DIRECTIONS];

export const EVALUATION_ERROR_CODES = {
  RUNNER_NOT_FOUND: "evaluations.runner_not_found",
  RUNNER_VERSION_NOT_FOUND: "evaluations.runner_version_not_found",
  RUNNER_NOT_PUBLISHED: "evaluations.runner_not_published",
  RUNNER_LINT_FAILED: "evaluations.runner_lint_failed",
  RUNNER_SPEC_DRIFT: "evaluations.runner_spec_drift",
  MODEL_NOT_FOUND: "evaluations.model_not_found",
  MODEL_VERSION_INVALID: "evaluations.model_version_invalid",
  DATASET_NOT_TEST: "evaluations.dataset_not_test",
  TEMPLATE_INCOMPATIBLE: "evaluations.template_incompatible",
  INVALID_INPUTS: "evaluations.invalid_inputs",
  RUN_ACTIVE: "evaluations.run_active",
  RUN_NOT_FOUND: "evaluations.run_not_found",
  ATTEMPT_NOT_FOUND: "evaluations.attempt_not_found",
  ACCESS_REVOKED: "evaluations.access_revoked",
  OUTPUTS_INVALID: "evaluations.outputs_invalid",
  WORKFLOW_MISSING: "evaluations.workflow_missing",
} as const;

export type EvaluationErrorCode =
  (typeof EVALUATION_ERROR_CODES)[keyof typeof EVALUATION_ERROR_CODES];

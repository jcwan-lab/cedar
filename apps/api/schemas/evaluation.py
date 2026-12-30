from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import Field

from apps.api.enums.runner import WorkflowTaskType
from apps.api.db.serialization import CedarInputSchema, CedarSchema, DisplayId
from apps.api.enums.evaluation import (
    EvaluationRunStatus,
    MetricDirection,
    ModelSourceType,
    RunnerVersionStatus,
)


class CreateRunnerRequest(CedarInputSchema):
    name: str = Field(min_length=1, max_length=128)
    description: str = Field(default="", max_length=2000)


class CreateRunnerVersionRequest(CedarInputSchema):
    template_id: UUID
    bound_model_id: UUID | None = None
    compatible_template_versions: list[int] = Field(default_factory=list)
    namespace: str = Field(default="evaluation", min_length=1, max_length=128)
    workflow_template_name: str = Field(min_length=1, max_length=128)
    workflow_template_spec: dict[str, Any]
    dependency_digests: dict[str, str] = Field(default_factory=dict)
    resource_preset: dict[str, Any] = Field(default_factory=dict)
    input_schema: dict[str, Any] = Field(default_factory=lambda: {"type": "object", "properties": {}})
    output_schema: dict[str, Any] = Field(default_factory=lambda: {"type": "object", "properties": {}})


class RunnerVersionResponse(CedarSchema):
    display_id: DisplayId
    id: UUID
    workspace_id: UUID
    runner_id: UUID
    version: int
    status: RunnerVersionStatus
    template_id: UUID
    bound_model_id: UUID | None = None
    compatible_template_versions: list[int]
    namespace: str
    workflow_template_name: str
    workflow_template_spec: dict[str, Any] = Field(default_factory=dict)
    spec_digest: str
    dependency_digests: dict[str, str]
    image_digests: list[str]
    resource_preset: dict[str, Any]
    input_schema: dict[str, Any]
    output_schema: dict[str, Any]
    published_at: datetime | None
    created_at: datetime


class RunnerResponse(CedarSchema):
    display_id: DisplayId
    id: UUID
    workspace_id: UUID
    name: str
    description: str
    versions: list[RunnerVersionResponse] = Field(default_factory=list)
    created_at: datetime


class CreateModelRequest(CedarInputSchema):
    name: str = Field(min_length=1, max_length=128)
    description: str = Field(default="", max_length=2000)


class CreateModelVersionRequest(CedarInputSchema):
    version_label: str = Field(min_length=1, max_length=128)
    source_type: ModelSourceType
    image_digest: str | None = Field(default=None, max_length=512)
    endpoint_url: str | None = Field(default=None, max_length=512)
    endpoint_version: str | None = Field(default=None, max_length=128)
    reproducibility_note: str = Field(default="", max_length=2000)


class ModelVersionResponse(CedarSchema):
    display_id: DisplayId
    id: UUID
    workspace_id: UUID
    model_id: UUID
    version_label: str
    source_type: ModelSourceType
    image_digest: str | None
    endpoint_url: str | None
    endpoint_version: str | None
    reproducibility_note: str
    created_at: datetime


class ModelResponse(CedarSchema):
    display_id: DisplayId
    id: UUID
    workspace_id: UUID
    name: str
    description: str
    versions: list[ModelVersionResponse] = Field(default_factory=list)
    created_at: datetime


class CreateEvaluationRunRequest(CedarInputSchema):
    dataset_version_id: UUID
    model_version_id: UUID
    runner_version_id: UUID
    inputs: dict[str, Any] = Field(default_factory=dict)


class EvaluationAlertResponse(CedarSchema):
    code: str
    sample_key: str | None = None
    params: dict[str, Any] = Field(default_factory=dict)
    message: str


class EvaluationMetricResponse(CedarSchema):
    metric_key: str
    value: float
    unit: str
    direction: MetricDirection
    valid_sample_count: int
    calculator_version: str


class EvaluationPredictionResponse(CedarSchema):
    display_id: DisplayId
    source_item_id: UUID
    stable_sample_key: str
    accepted_revision_id: UUID
    reference_payload: dict[str, Any]
    prediction_payload: dict[str, Any]
    sample_metrics: dict[str, Any]
    is_empty_prediction: bool


class EvaluationAttemptResponse(CedarSchema):
    id: UUID
    run_id: UUID
    attempt_number: int
    status: EvaluationRunStatus
    argo_namespace: str
    argo_workflow_name: str
    argo_workflow_uid: str | None
    argo_phase: str | None
    outputs_manifest_digest: str | None
    alerts: list[EvaluationAlertResponse] = Field(default_factory=list)
    node_diagnostics: list[dict[str, Any]] = Field(default_factory=list)
    error_code: str | None
    error_message: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


class EvaluationRunResponse(CedarSchema):
    display_id: DisplayId
    type: Literal[WorkflowTaskType.EVALUATION]
    id: UUID
    workspace_id: UUID
    dataset_version_id: UUID
    model_version_id: UUID
    runner_version_id: UUID
    status: EvaluationRunStatus
    inputs: dict[str, Any]
    request_snapshot: dict[str, Any]
    latest_attempt: EvaluationAttemptResponse | None = None
    attempts: list[EvaluationAttemptResponse] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class EvaluationReportResponse(CedarSchema):
    run: EvaluationRunResponse
    attempt: EvaluationAttemptResponse
    metrics: list[EvaluationMetricResponse]
    predictions: list[EvaluationPredictionResponse]
    metrics_download_url: str | None = None
    predictions_download_url: str | None = None


class EvaluationCompareResponse(CedarSchema):
    comparable: bool
    differences: list[str]
    changed_inputs: list[str] = Field(default_factory=list)
    left: EvaluationReportResponse
    right: EvaluationReportResponse


class ArgoPipelineNodeResponse(CedarSchema):
    id: str
    name: str
    phase: str
    dependencies: list[str] = Field(default_factory=list)
    message: str = ""
    started_at: str | None = None
    finished_at: str | None = None


class ArgoPipelineSnapshotResponse(CedarSchema):
    type: str = "pipeline_snapshot"
    run_id: UUID
    attempt_id: UUID
    attempt_number: int
    status: EvaluationRunStatus
    dataset_name: str
    dataset_version_label: str
    manifest_digest: str
    model_label: str
    runner_label: str
    argo_namespace: str
    argo_workflow_name: str
    argo_workflow_uid: str | None
    argo_phase: str | None
    is_terminal: bool
    nodes: list[ArgoPipelineNodeResponse]
    alerts: list[EvaluationAlertResponse] = Field(default_factory=list)
    updated_at: datetime


class ArgoWorkflowYamlResponse(CedarSchema):
    run_id: UUID
    attempt_id: UUID
    attempt_number: int
    workflow_name: str
    namespace: str
    runner_label: str
    spec_digest: str
    yaml: str


class ArgoNodeLogsResponse(CedarSchema):
    run_id: UUID
    attempt_id: UUID
    node_id: str
    node_name: str
    pod_name: str
    container_name: str = "main"
    phase: str
    image: str | None = None
    command: list[str] = Field(default_factory=list)
    message: str = ""
    started_at: str | None = None
    finished_at: str | None = None
    inputs: dict[str, Any] = Field(default_factory=dict)
    outputs: dict[str, Any] = Field(default_factory=dict)
    node_yaml: str = ""
    logs: list[str] = Field(default_factory=list)


class RetryArgoNodeRequest(CedarInputSchema):
    restart_successful: bool = True
    node_field_selector: str | None = Field(default=None, max_length=256)
    parameters: dict[str, Any] = Field(default_factory=dict)

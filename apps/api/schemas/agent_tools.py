from datetime import datetime
from typing import Literal, Self
from uuid import UUID

from pydantic import AliasChoices, AwareDatetime, Field, model_validator

from apps.api.db.serialization import CedarInputSchema, CedarSchema
from apps.api.enums.access import ModuleKey
from apps.api.enums.datasets import DatasetPurpose
from apps.api.enums.evaluation import EvaluationErrorCode, MetricDirection
from apps.api.schemas.evaluation import EvaluationMetricResponse
from apps.api.enums.runner import WorkflowTaskStatus, WorkflowTaskType


class InspectAttemptInput(CedarInputSchema):
    workspace_id: UUID
    task_id: UUID = Field(validation_alias=AliasChoices("task_id", "run_id"))
    attempt_id: UUID | None = Field(default=None, description="Omit to inspect the latest attempt.")

    @property
    def run_id(self) -> UUID:
        return self.task_id


class InspectAttemptResult(CedarSchema):
    type: Literal[WorkflowTaskType.EVALUATION]
    task_id: UUID
    run_id: UUID
    attempt_id: UUID
    attempt_number: int
    status: WorkflowTaskStatus
    argo_phase: str | None
    error_code: EvaluationErrorCode | None
    alert_count: int
    missing_prediction_count: int
    missing_sample_keys: list[str] = Field(max_length=10)
    insufficient_evidence: bool = Field(description="Failure has no sample-level missing prediction evidence.")


class PageInput(CedarInputSchema):
    limit: int = Field(default=20, ge=1, le=100, strict=True)
    offset: int = Field(default=0, ge=0, le=2_147_483_647, strict=True)


class ListWorkflowTasksInput(PageInput):
    workspace_id: UUID
    type: Literal[WorkflowTaskType.EVALUATION] = Field(description="Only evaluation is queryable today.")
    status: WorkflowTaskStatus | None = None
    created_from: AwareDatetime | None = Field(default=None, description="Inclusive creation time with timezone.")
    created_before: AwareDatetime | None = Field(default=None, description="Exclusive creation time with timezone.")
    query: str | None = Field(default=None, min_length=1, max_length=128, description="Runner or model name fragment, or # followed by an exact task number.")

    @model_validator(mode="after")
    def validate_range(self) -> Self:
        if self.created_from and self.created_before and self.created_from >= self.created_before:
            raise ValueError("created_from must precede created_before")
        return self


class WorkflowTaskSummary(CedarSchema):
    task_id: UUID = Field(description="Pass this ID as task_id to inspect_attempt.")
    type: Literal[WorkflowTaskType.EVALUATION]
    status: WorkflowTaskStatus
    created_at: datetime
    latest_attempt_id: UUID | None
    runner_name: str | None
    model_name: str | None
    dataset_version_id: UUID | None


class ListWorkflowTasksResult(CedarSchema):
    items: list[WorkflowTaskSummary]
    next_offset: int | None


class VisibleWorkspace(CedarSchema):
    workspace_id: UUID
    name: str
    slug: str
    modules: list[ModuleKey]


class WorkspaceList(CedarSchema):
    items: list[VisibleWorkspace]
    next_offset: int | None


class TraceVersionInput(CedarInputSchema):
    workspace_id: UUID
    version_id: UUID


class SourceReference(CedarSchema):
    project_id: UUID
    batch_id: UUID
    source_item_id: UUID
    accepted_revision_id: UUID


class VersionTrace(CedarSchema):
    dataset_id: UUID
    dataset_name: str
    version_id: UUID
    version_number: int
    purpose: DatasetPurpose
    parent_version_id: UUID | None
    member_count: int
    sources: list[SourceReference] | None = Field(max_length=10, description="Up to ten frozen references if authorized.")


class ReportSummary(CedarSchema):
    task_id: UUID
    attempt_id: UUID
    status: WorkflowTaskStatus
    dataset_version_id: UUID | None
    metrics: list[EvaluationMetricResponse] = Field(max_length=100)
    metrics_truncated: bool
    expected_count: int
    predicted_count: int | None
    coverage: float | None = Field(description="Non-empty predictions / frozen members, if available.")
    anomaly_count: int | None
    anomaly_keys: list[str] = Field(max_length=10)


class CompareRunsInput(CedarInputSchema):
    workspace_id: UUID
    baseline_task_id: UUID = Field(validation_alias=AliasChoices("baseline_task_id", "baseline_run_id"))
    candidate_task_id: UUID = Field(validation_alias=AliasChoices("candidate_task_id", "candidate_run_id"))

    @model_validator(mode="after")
    def distinct_tasks(self) -> Self:
        if self.baseline_task_id == self.candidate_task_id:
            raise ValueError("Choose two different tasks")
        return self


class MetricDelta(CedarSchema):
    metric_key: str
    unit: str
    direction: MetricDirection
    baseline: float
    candidate: float
    delta: float = Field(description="Candidate minus baseline.")
    change: Literal["improved", "unchanged", "regressed"]


class RunComparison(CedarSchema):
    baseline_attempt_id: UUID
    candidate_attempt_id: UUID
    comparable: bool
    differences: list[str]
    changed_inputs: list[str] = Field(max_length=20)
    changed_input_count: int
    metrics: list[MetricDelta] = Field(max_length=100)

from datetime import datetime
from typing import Any, Self
from uuid import UUID

from pydantic import Field, field_validator, model_validator

from apps.api.db.serialization import CedarInputSchema, CedarSchema, DisplayId
from apps.api.enums.workflow import (
    ActivitySignalType,
    ClaimMode,
    DraftModule,
    StepAttemptStatus,
    StepKind,
    WorkItemLifecycle,
)


class CreateWorkspaceGroupRequest(CedarInputSchema):
    name: str = Field(min_length=1, max_length=128)


class RenameWorkspaceGroupRequest(CedarInputSchema):
    name: str = Field(min_length=1, max_length=128)


class WorkspaceGroupMemberActionRequest(CedarInputSchema):
    user_id: UUID


class WorkspaceGroupResponse(CedarSchema):
    display_id: DisplayId
    id: UUID
    workspace_id: UUID
    name: str
    member_user_ids: list[UUID]
    bound_project_ids: list[UUID]


class Participant(CedarSchema):
    user_id: UUID
    username: str


class PublishedTemplateOption(CedarSchema):
    id: UUID
    name: str
    version: int


class WorkflowOptions(CedarSchema):
    participants: list[Participant]
    templates: list[PublishedTemplateOption]


class StepAssignment(CedarInputSchema):
    assigned_user_ids: list[UUID] = Field(default_factory=list)
    assigned_group_ids: list[UUID] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_assignment(self) -> Self:
        if not self.assigned_user_ids and not self.assigned_group_ids:
            raise ValueError("Assign at least one person or group")
        for ids in (self.assigned_user_ids, self.assigned_group_ids):
            if len(ids) != len(set(ids)):
                raise ValueError("Duplicate assignment")
        return self


class DraftSnapshotResponse(CedarSchema):
    draft_id: UUID
    workspace_id: UUID
    module: DraftModule
    entity_id: str
    baseline_ref: str
    version: int
    is_closed: bool
    payload: dict[str, Any]
    author_id: UUID | None
    updated_at: datetime


class BatchStepInput(StepAssignment):
    name: str = Field(min_length=1, max_length=128)
    kind: StepKind
    claim_mode: ClaimMode = ClaimMode.SINGLE
    lease_seconds: int = Field(default=900, ge=30, le=86400)
    reservation_seconds: int = Field(default=1800, ge=30, le=86400)
    max_reserved_per_user: int = Field(default=5, ge=1, le=100)
    allow_self_review: bool = False
    inactivity_threshold_seconds: int = Field(default=180, ge=30, le=3600)


class ConfigureBatchStepsRequest(CedarInputSchema):
    steps: list[BatchStepInput] = Field(min_length=1)


class UpdateBatchStepRequest(CedarInputSchema):
    assignment: StepAssignment | None = None

    @field_validator("assignment")
    @classmethod
    def reject_null(cls, value: StepAssignment | None) -> StepAssignment:
        if value is None:
            raise ValueError("Provide an assignment or omit the field")
        return value

    claim_mode: ClaimMode | None = None
    max_reserved_per_user: int | None = Field(default=None, ge=1, le=100)
    lease_seconds: int | None = Field(default=None, ge=30, le=86400)
    reservation_seconds: int | None = Field(default=None, ge=30, le=86400)
    allow_self_review: bool | None = None


class BatchStepResponse(CedarSchema):
    display_id: DisplayId
    id: UUID
    batch_id: UUID
    step_order: int
    name: str
    kind: StepKind
    claim_mode: ClaimMode
    lease_seconds: int
    reservation_seconds: int
    max_reserved_per_user: int
    allow_self_review: bool
    assigned_user_ids: list[str]
    assigned_group_ids: list[str]
    inactivity_threshold_seconds: int


class SourceItemInput(CedarInputSchema):
    stable_sample_key: str = Field(min_length=1, max_length=128)
    input_payload: dict[str, Any]
    priority: int = 0


class ImportBatchSamplesRequest(CedarInputSchema):
    samples: list[SourceItemInput] = Field(min_length=1)


class WorkItemSummaryResponse(CedarSchema):
    work_item_id: UUID
    source_item_id: UUID
    stable_sample_key: str
    lifecycle: WorkItemLifecycle
    current_attempt_id: UUID | None
    current_step_id: UUID | None
    current_status: StepAttemptStatus | None
    current_round: int | None


class ClaimNextRequest(CedarInputSchema):
    step_id: UUID
    idempotency_key: str = Field(min_length=1, max_length=128)
    count: int = Field(default=1, ge=1, le=50)


class StepAttemptResponse(CedarSchema):
    display_id: DisplayId
    id: UUID
    workspace_id: UUID
    batch_id: UUID
    work_item_id: UUID
    source_item_id: UUID
    stable_sample_key: str
    step_id: UUID
    step_kind: StepKind
    round: int
    status: StepAttemptStatus
    designated_user_id: UUID | None
    input_payload: dict[str, Any]
    input_revision_id: UUID | None
    input_revision_payload: dict[str, Any] | None
    submitted_revision_id: UUID | None
    return_reason: str | None
    lease_holder_id: UUID | None
    lease_generation: int
    lease_expires_at: datetime | None
    reserved_until: datetime | None = None
    draft: DraftSnapshotResponse | None = None


class ClaimNextResponse(CedarSchema):
    mode: ClaimMode
    attempts: list[StepAttemptResponse]


class OpenReservedRequest(CedarInputSchema):
    attempt_id: UUID


class ReleaseRemainingRequest(CedarInputSchema):
    step_id: UUID


class SaveAttemptDraftRequest(CedarInputSchema):
    payload: dict[str, Any]
    expected_version: int = Field(ge=0)
    lease_generation: int = Field(ge=1)
    request_id: str = Field(min_length=1, max_length=128)


class RenewLeaseRequest(CedarInputSchema):
    lease_generation: int = Field(ge=1)


class SubmitAnnotationRequest(CedarInputSchema):
    payload: dict[str, Any]
    lease_generation: int = Field(ge=1)
    expected_draft_version: int | None = Field(default=None, ge=0)
    idempotency_key: str = Field(min_length=1, max_length=128)


class ReviewDecisionRequest(CedarInputSchema):
    approved: bool
    lease_generation: int = Field(ge=1)
    return_to_step_id: UUID | None = None
    return_reason: str | None = Field(default=None, max_length=2000)
    idempotency_key: str = Field(min_length=1, max_length=128)


class SubmissionResultResponse(CedarSchema):
    attempt: StepAttemptResponse
    work_item_lifecycle: WorkItemLifecycle
    next_attempt_id: UUID | None
    accepted_item_id: UUID | None


class AssignAttemptRequest(CedarInputSchema):
    user_id: UUID | None = None


class CancelWorkItemRequest(CedarInputSchema):
    reason: str = Field(min_length=1, max_length=1000)


class SkipAttemptRequest(CedarInputSchema):
    lease_generation: int = Field(ge=1)
    reason: str = Field(default="", max_length=500)
    cooldown_seconds: int = Field(default=600, ge=1, le=86400)


class ReportActivityRequest(CedarInputSchema):
    lease_generation: int = Field(ge=1)
    event_seq: int = Field(ge=1)
    activity_type: ActivitySignalType
    duration_seconds: int = Field(ge=0, le=60)
    active_audio_progress: bool = False


class ReportActivityResponse(CedarSchema):
    recorded: bool
    counted_seconds: int
    lease_renewed: bool
    lease_expires_at: datetime | None
    needs_reading_confirm: bool = False


class ActiveTimeSummaryResponse(CedarSchema):
    attempt_id: UUID
    totals_by_user: dict[str, int]
    total_seconds: int


class MyTaskStepSummary(CedarSchema):
    display_id: DisplayId
    id: UUID
    step_order: int = 1
    name: str
    kind: StepKind
    claim_mode: ClaimMode = ClaimMode.SINGLE
    max_reserved_per_user: int = 5
    total_count: int = 0
    ready_count: int = 0
    in_progress_count: int = 0
    completed_count: int = 0
    returned_count: int = 0
    cancelled_count: int = 0


class MyClaimedTaskResponse(CedarSchema):
    display_id: DisplayId
    attempt_id: UUID
    work_item_id: UUID
    source_item_id: UUID
    stable_sample_key: str
    project_id: UUID
    project_name: str
    batch_id: UUID
    batch_name: str
    step_id: UUID
    step_name: str
    step_kind: StepKind
    round: int
    claim_state: str
    expires_at: datetime | None = None
    template_name: str = ""
    renderer_key: str = "generic_form"
    annotation_schema: dict[str, Any] = Field(default_factory=dict)


class MyTaskBatchSummary(CedarSchema):
    display_id: DisplayId
    id: UUID
    name: str
    template_version_id: UUID
    template_name: str
    renderer_key: str
    annotation_schema: dict[str, Any]
    total_items: int = 0
    steps: list[MyTaskStepSummary]


class MyTaskProjectResponse(CedarSchema):
    display_id: DisplayId
    project_id: UUID
    project_name: str
    project_description: str
    batches: list[MyTaskBatchSummary]


class BatchStepBrief(CedarSchema):
    display_id: DisplayId
    assigned_user_ids: list[str]
    assigned_group_ids: list[str]
    id: UUID
    name: str
    kind: str
    step_order: int
    claim_mode: ClaimMode = ClaimMode.SINGLE
    max_reserved_per_user: int = 5
    lease_seconds: int = 900
    reservation_seconds: int = 1800
    allow_self_review: bool = False


class ProjectBatchProgressResponse(CedarSchema):
    display_id: DisplayId
    reviewer_user_ids: list[str]
    reviewer_group_ids: list[str]
    batch_id: UUID
    batch_name: str
    template_version_id: UUID
    template_id: UUID | None = None
    template_name: str = ""
    template_version: int = 1
    source_media_count: int = 0
    source_download_url: str | None = None
    total_items: int
    ready_count: int
    in_progress_count: int
    submitted_count: int
    accepted_count: int
    returned_count: int
    completion_rate: float
    steps: list[BatchStepBrief]
    created_at: datetime


class ProjectOverviewResponse(CedarSchema):
    project_id: UUID
    project_name: str
    template_id: UUID | None = None
    template_name: str | None = None
    template_version: int | None = None
    template_sources: list[str] = Field(default_factory=list)
    source_media_count: int = 0
    source_download_url: str | None = None
    total_batches: int
    total_items: int
    accepted_items: int
    in_progress_items: int
    returned_attempts: int
    overall_completion_rate: float
    batches: list[ProjectBatchProgressResponse]


class ProjectTaskDetailRow(CedarSchema):
    display_id: DisplayId
    attempt_id: UUID
    work_item_id: UUID
    source_item_id: UUID
    stable_sample_key: str
    batch_id: UUID
    batch_name: str
    step_id: UUID
    step_name: str
    step_kind: str
    round: int
    status: str
    assignee_user_id: UUID | None
    assignee_username: str | None
    started_at: datetime | None
    finished_at: datetime | None
    return_reason: str | None
    accepted_revision_id: UUID | None
    input_payload: dict[str, Any]
    annotation_payload: dict[str, Any]


class ProjectDataWorkflowTrailEntry(CedarSchema):
    attempt_id: UUID
    step_id: UUID
    step_name: str
    step_kind: str
    round: int
    status: str
    assignee_username: str | None
    started_at: datetime | None
    finished_at: datetime | None
    return_reason: str | None
    submitted_revision_id: UUID | None


class ProjectDataDetailRow(CedarSchema):
    display_id: DisplayId
    source_item_id: UUID
    stable_sample_key: str
    batch_id: UUID
    batch_name: str
    current_status: str
    accepted_revision_id: UUID | None
    input_payload: dict[str, Any]
    latest_payload: dict[str, Any]
    trail: list[ProjectDataWorkflowTrailEntry]


class ProjectDetailsResponse(CedarSchema):
    project_id: UUID
    tasks: list[ProjectTaskDetailRow]
    items: list[ProjectDataDetailRow]


class ProjectMemberMetricRow(CedarSchema):
    user_id: UUID
    username: str
    batch_id: UUID
    batch_name: str
    step_id: UUID
    step_name: str
    step_kind: str
    claimed_count: int
    submitted_count: int
    accepted_count: int
    returned_count: int
    active_seconds: int
    avg_seconds_per_submit: float


class ProjectMetricsResponse(CedarSchema):
    project_id: UUID
    total_active_seconds: int
    total_submitted: int
    rows: list[ProjectMemberMetricRow]

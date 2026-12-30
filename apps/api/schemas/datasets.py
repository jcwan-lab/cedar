from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import Field, field_validator, model_validator

from apps.api.db.serialization import CedarInputSchema, CedarSchema, DisplayId
from apps.api.enums.datasets import (
    DatasetPurpose,
    ExportFormat,
    ExportStatus,
    MemberDiffStatus,
    ProjectExportMode,
)


class CreateFolderRequest(CedarInputSchema):
    name: str = Field(min_length=1, max_length=128)
    parent_id: UUID | None = None
    description: str = Field(default="", max_length=2000)
    template_id: UUID | None = None


class UpdateFolderRequest(CedarInputSchema):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    description: str | None = Field(default=None, max_length=2000)
    template_id: UUID | None = None
    clear_template: bool = False


class MoveFolderRequest(CedarInputSchema):
    new_parent_id: UUID | None = None


class GrantFolderMemberRequest(CedarInputSchema):
    user_id: UUID


class DatasetFolderResponse(CedarSchema):
    display_id: DisplayId
    id: UUID
    workspace_id: UUID
    parent_id: UUID | None
    name: str
    description: str = ""
    template_id: UUID | None = None
    member_user_ids: list[UUID]
    auto_granted_ancestor_ids: list[UUID] = Field(default_factory=list)


class CreateDatasetRequest(CedarInputSchema):
    folder_id: UUID
    template_id: UUID | None = None
    name: str = Field(min_length=1, max_length=128)
    description: str = Field(default="", max_length=2000)
    language: str = Field(default="", max_length=64)


class MoveDatasetRequest(CedarInputSchema):
    folder_id: UUID


class UpdateDatasetRequest(CedarInputSchema):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    description: str | None = Field(default=None, max_length=2000)
    language: str | None = Field(default=None, max_length=64)
    folder_id: UUID | None = None


class DatasetResponse(CedarSchema):
    display_id: DisplayId
    id: UUID
    workspace_id: UUID
    folder_id: UUID
    template_id: UUID
    name: str
    description: str
    language: str = ""
    member_count: int
    has_draft: bool = False
    created_at: datetime


class DatasetListResponse(CedarSchema):
    total: int
    items: list[DatasetResponse]


class RegressRevisionsRequest(CedarInputSchema):
    accepted_revision_ids: list[UUID] = Field(min_length=1)
    idempotency_key: str = Field(min_length=1, max_length=128)


class DatasetMemberResponse(CedarSchema):
    dataset_id: UUID
    source_item_id: UUID
    stable_sample_key: str
    accepted_revision_id: UUID
    accepted_revision_created_at: datetime


class DatasetItemSummary(CedarSchema):
    draft_version: int
    source_item_id: UUID
    stable_sample_key: str


class DatasetItemPage(CedarSchema):
    items: list[DatasetItemSummary]
    total: int


class DatasetDraftReviewRequest(CedarInputSchema):
    draft_version_id: UUID
    approved: bool = Field(strict=True)
    reason: str = Field(default="", max_length=2000)

    @model_validator(mode="after")
    def require_return_reason(self) -> "DatasetDraftReviewRequest":
        if not self.approved and not self.reason.strip():
            raise ValueError("A return reason is required")
        return self


class DatasetDraftReviewInfo(CedarSchema):
    draft_version_id: UUID
    can_review: bool
    return_reason: str | None = None
    accepted_payload: dict[str, Any]


class DatasetDraftReviewResult(CedarSchema):
    approved: bool
    revision_id: UUID | None


class DatasetItemDetailResponse(CedarSchema):
    display_id: DisplayId
    review: DatasetDraftReviewInfo | None = None
    template_version_id: UUID
    source_item_id: UUID
    stable_sample_key: str
    accepted_revision_id: UUID
    status: str  # "draft" | "published"
    published_version_label: str | None = None
    input_payload: dict[str, Any] = Field(default_factory=dict)
    annotation_payload: dict[str, Any] = Field(default_factory=dict)
    draft_version: int = 0
    draft_updated_at: datetime | None = None


class SaveDatasetItemDraftRequest(CedarInputSchema):
    baseline_revision_id: UUID | None = None
    payload: dict[str, Any]
    expected_version: int = Field(ge=0)
    request_id: str = Field(min_length=1, max_length=128)


class PublishDatasetVersionRequest(CedarInputSchema):
    purpose: DatasetPurpose
    parent_version_id: UUID | None = None
    split_batch_id: str | None = Field(default=None, max_length=128)
    split_seed: int | None = None
    selection_criteria: dict[str, Any] = Field(default_factory=dict)
    source_item_ids: list[UUID] | None = None

    @field_validator("source_item_ids")
    @classmethod
    def unique_selection(cls, ids: list[UUID] | None) -> list[UUID] | None:
        if ids is not None and len(ids) != len(set(ids)):
            raise ValueError("Select each source item only once")
        return ids


class VersionMemberResponse(CedarSchema):
    source_item_id: UUID
    stable_sample_key: str
    accepted_revision_id: UUID
    previous_revision_id: UUID | None = None
    template_version_id: UUID
    input_artifact_digest: str
    sample_digest: str


class DatasetVersionListItemResponse(CedarSchema):
    display_id: DisplayId
    id: UUID
    dataset_id: UUID
    dataset_name: str
    version_number: int
    version_label: str
    purpose: DatasetPurpose
    template_id: UUID
    manifest_digest: str
    member_count: int
    created_at: datetime


class DatasetVersionResponse(CedarSchema):
    display_id: DisplayId
    id: UUID
    workspace_id: UUID
    dataset_id: UUID
    version_number: int
    purpose: DatasetPurpose
    parent_version_id: UUID | None
    split_batch_id: str | None
    split_seed: int | None
    selection_criteria: dict[str, Any]
    template_id: UUID
    template_version_ids: list[str]
    manifest_digest: str
    rule_version: str
    member_count: int
    members: list[VersionMemberResponse] = Field(default_factory=list)
    created_at: datetime


class CreateExportRequest(CedarInputSchema):
    dataset_version_id: UUID
    recipe_name: str = Field(default="unspecified", min_length=1, max_length=128)
    export_format: ExportFormat = ExportFormat.JSONL
    include_attachments: bool = True
    field_mapping: dict[str, Any] = Field(default_factory=dict)
    transforms: dict[str, Any] = Field(default_factory=dict)
    notes: str = Field(default="", max_length=2000)


class ExportRecordResponse(CedarSchema):
    display_id: DisplayId
    id: UUID
    workspace_id: UUID
    dataset_version_id: UUID
    requested_by: UUID | None = None
    requested_by_username: str | None = None
    recipe_name: str
    export_format: ExportFormat
    include_attachments: bool = True
    attachment_count: int = 0
    field_mapping: dict[str, Any]
    transforms: dict[str, Any]
    exporter_version: str
    notes: str
    status: ExportStatus
    artifact_storage_key: str | None
    artifact_digest: str | None
    manifest_digest: str
    error_message: str | None = None
    job_id: UUID | None = None
    progress_percent: int = 0
    download_url: str | None = None
    download_expires_at: datetime | None = None
    created_at: datetime
    completed_at: datetime | None


class CreateProjectExportTaskRequest(CedarInputSchema):
    mode: ProjectExportMode = ProjectExportMode.DOWNLOAD
    batch_id: UUID | None = None
    status: Literal["all", "accepted", "completed", "in_progress", "returned"] = "all"
    search: str | None = None
    format: Literal["jsonl", "csv"] = "jsonl"
    include_attachments: bool = True
    target_dataset_id: UUID | None = None


class ProjectExportTaskResponse(CedarSchema):
    display_id: DisplayId
    id: UUID
    workspace_id: UUID
    project_id: UUID
    mode: ProjectExportMode
    status: ExportStatus
    batch_id: UUID | None = None
    batch_name: str | None = None
    status_filter: str
    search_query: str | None = None
    export_format: str | None = None
    include_attachments: bool = True
    attachment_count: int = 0
    target_dataset_id: UUID | None = None
    target_dataset_name: str | None = None
    filename: str | None = None
    row_count: int = 0
    artifact_digest: str | None = None
    download_url: str | None = None
    download_expires_at: datetime | None = None
    error_message: str | None = None
    job_id: UUID | None = None
    progress_percent: int = 0
    created_by: UUID | None = None
    created_by_username: str | None = None
    created_at: datetime
    completed_at: datetime | None = None


class ImportPreannotationsRequest(CedarInputSchema):
    file_format: Literal["jsonl", "csv"]
    content: str = Field(min_length=1)
    sample_key_field: str = Field(min_length=1, max_length=128)
    input_mapping: dict[str, Any] = Field(default_factory=dict)
    annotation_mapping: dict[str, Any] = Field(default_factory=dict)
    media_assets: dict[str, dict[str, Any]] = Field(default_factory=dict)
    preview_only: bool = False


class ImportedPreannotationItemResponse(CedarSchema):
    stable_sample_key: str
    input_payload: dict[str, Any]
    annotation_payload: dict[str, Any] | None
    work_item_id: UUID | None = None
    baseline_revision_id: UUID | None = None


class LineageVersionNode(CedarSchema):
    id: UUID
    version_number: int
    version_label: str
    purpose: DatasetPurpose
    parent_version_id: UUID | None
    split_batch_id: str | None
    manifest_digest: str
    member_count: int
    is_current: bool = False
    created_at: datetime


class LineageUpstreamSample(CedarSchema):
    stable_sample_key: str
    project_id: UUID
    project_name: str
    batch_id: UUID
    batch_name: str
    source_item_id: UUID
    accepted_revision_id: UUID
    revision_chain: list[UUID]
    sample_digest: str


class LineageDownstreamExport(CedarSchema):
    id: UUID
    recipe_name: str
    export_format: ExportFormat
    status: ExportStatus
    artifact_digest: str | None
    download_url: str | None
    created_at: datetime


class LineageDownstreamEvaluation(CedarSchema):
    run_id: UUID
    status: str
    model_label: str
    runner_label: str
    argo_workflow_name: str | None
    metrics: list[dict[str, Any]]
    created_at: datetime


class DatasetVersionLineageResponse(CedarSchema):
    version_id: UUID
    dataset_id: UUID
    dataset_name: str
    folder_path: str
    version_label: str
    purpose: DatasetPurpose
    manifest_digest: str
    split_batch_id: str | None
    parent_version_id: UUID | None
    derivation_chain: list[LineageVersionNode]
    upstream_sources: list[LineageUpstreamSample]
    downstream_exports: list[LineageDownstreamExport]
    downstream_evaluations: list[LineageDownstreamEvaluation]


class VersionMemberDiffItemResponse(CedarSchema):
    display_id: DisplayId
    membership_display_id: DisplayId
    membership_id: UUID
    source_item_id: UUID
    stable_sample_key: str
    accepted_revision_id: UUID
    sample_digest: str
    input_artifact_digest: str
    diff_status: MemberDiffStatus
    base_sample_digest: str | None = None
    created_at: datetime


class VersionMemberCountsResponse(CedarSchema):
    all: int
    unchanged: int
    modified: int
    added: int


class DatasetVersionMembersPageResponse(CedarSchema):
    version_id: UUID
    dataset_id: UUID
    dataset_name: str
    version_number: int
    version_label: str
    purpose: DatasetPurpose
    manifest_digest: str
    base_version_id: UUID | None
    base_version_label: str | None
    created_at: datetime
    counts: VersionMemberCountsResponse
    total: int
    items: list[VersionMemberDiffItemResponse]


class ItemMembershipHistoryEntry(CedarSchema):
    membership_display_id: DisplayId
    version_id: UUID
    version_number: int
    version_label: str
    purpose: DatasetPurpose
    membership_id: UUID
    accepted_revision_id: UUID
    sample_digest: str
    input_artifact_digest: str
    diff_status: MemberDiffStatus
    annotation_payload: dict[str, Any]
    created_at: datetime


class ItemDatasetUsageEntry(CedarSchema):
    dataset_id: UUID
    dataset_name: str
    version_labels: list[str]


class ItemProjectSourceEntry(CedarSchema):
    project_id: UUID
    project_name: str
    batch_id: UUID
    batch_name: str
    revision_id: UUID
    revision_chain: list[UUID]


class DatasetItemLineageResponse(CedarSchema):
    dataset_id: UUID
    dataset_name: str
    source_item_id: UUID
    stable_sample_key: str
    input_payload: dict[str, Any]
    memberships: list[ItemMembershipHistoryEntry]
    dataset_usages: list[ItemDatasetUsageEntry]
    project_sources: list[ItemProjectSourceEntry]

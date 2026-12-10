from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import Field

from apps.api.db.serialization import CedarInputSchema, CedarSchema
from apps.api.enums.datasets import DatasetPurpose, ExportFormat, ExportStatus


class CreateFolderRequest(CedarInputSchema):
    name: str = Field(min_length=1, max_length=128)
    parent_id: UUID | None = None


class MoveFolderRequest(CedarInputSchema):
    new_parent_id: UUID | None = None


class GrantFolderMemberRequest(CedarInputSchema):
    user_id: UUID


class DatasetFolderResponse(CedarSchema):
    id: UUID
    workspace_id: UUID
    parent_id: UUID | None
    name: str
    member_user_ids: list[UUID]
    auto_granted_ancestor_ids: list[UUID] = Field(default_factory=list)


class CreateDatasetRequest(CedarInputSchema):
    folder_id: UUID
    template_id: UUID
    name: str = Field(min_length=1, max_length=128)
    description: str = Field(default="", max_length=2000)


class DatasetResponse(CedarSchema):
    id: UUID
    workspace_id: UUID
    folder_id: UUID
    template_id: UUID
    name: str
    description: str
    member_count: int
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


class PublishDatasetVersionRequest(CedarInputSchema):
    purpose: DatasetPurpose
    parent_version_id: UUID | None = None
    split_batch_id: str | None = Field(default=None, max_length=128)
    split_seed: int | None = None
    selection_criteria: dict[str, Any] = Field(default_factory=dict)
    source_item_ids: list[UUID] | None = None


class VersionMemberResponse(CedarSchema):
    source_item_id: UUID
    stable_sample_key: str
    accepted_revision_id: UUID
    previous_revision_id: UUID | None = None
    template_version_id: UUID
    input_artifact_digest: str
    sample_digest: str


class DatasetVersionListItemResponse(CedarSchema):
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
    field_mapping: dict[str, Any] = Field(default_factory=dict)
    transforms: dict[str, Any] = Field(default_factory=dict)
    notes: str = Field(default="", max_length=2000)


class ExportRecordResponse(CedarSchema):
    id: UUID
    workspace_id: UUID
    dataset_version_id: UUID
    recipe_name: str
    export_format: ExportFormat
    field_mapping: dict[str, Any]
    transforms: dict[str, Any]
    exporter_version: str
    notes: str
    status: ExportStatus
    artifact_storage_key: str | None
    artifact_digest: str | None
    manifest_digest: str
    download_url: str | None = None
    download_expires_at: datetime | None = None
    created_at: datetime
    completed_at: datetime | None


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

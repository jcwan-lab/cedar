"""Typed drafts for the isolated Web actions. The session owns the actor and execution key."""

from typing import Literal
from uuid import UUID
from pydantic import Field, JsonValue, model_validator
from typing import Self
from apps.api.db.serialization import CedarInputSchema
from apps.api.enums.datasets import ProjectExportMode, ExportFormat
from apps.api.schemas import datasets, dialogue, evaluation, templates, workflow


class EmptyParams(CedarInputSchema):
    pass


class ClaimParams(CedarInputSchema):
    count: int = Field(ge=1, le=50, strict=True, default=1)


class SaveParams(CedarInputSchema):
    payload: dict[str, JsonValue]
    expected_version: int = Field(ge=0, strict=True)
    lease_generation: int = Field(ge=1, strict=True)


class SkipParams(workflow.SkipAttemptRequest):
    pass


class ItemParams(CedarInputSchema):
    source_item_id: UUID
    baseline_revision_id: UUID
    payload: dict[str, JsonValue]
    expected_version: int = Field(ge=0, strict=True)


class ReviewParams(datasets.DatasetDraftReviewRequest):
    source_item_id: UUID


class MoveParams(CedarInputSchema):
    new_parent_id: UUID | None


class DownloadParams(datasets.CreateProjectExportTaskRequest):
    mode: Literal[ProjectExportMode.DOWNLOAD] = ProjectExportMode.DOWNLOAD
    target_dataset_id: None = None


class MigrateParams(datasets.CreateProjectExportTaskRequest):
    mode: Literal[ProjectExportMode.MIGRATE] = ProjectExportMode.MIGRATE
    target_dataset_id: UUID = Field(...)


class ExportParams(CedarInputSchema):
    recipe_name: str = Field(default="unspecified", min_length=1, max_length=128)
    export_format: ExportFormat = ExportFormat.JSONL
    include_attachments: bool = Field(default=True, strict=True)
    field_mapping: dict[str, JsonValue] = Field(default_factory=dict)
    transforms: dict[str, JsonValue] = Field(default_factory=dict)
    notes: str = Field(default="", max_length=2000)


class WebDraft(CedarInputSchema):
    target_id: UUID

    @model_validator(mode="after")
    def size_limit(self) -> Self:
        if len(self.model_dump_json().encode()) > 1048576:
            raise ValueError("Draft exceeds the isolated preview size limit")
        return self


class ConfigureBatchStepsDraft(WebDraft):
    tool: Literal["configure_batch_steps"]
    params: workflow.ConfigureBatchStepsRequest


class UpdateBatchStepDraft(WebDraft):
    tool: Literal["update_batch_step"]
    params: workflow.UpdateBatchStepRequest


class ImportBatchSamplesDraft(WebDraft):
    tool: Literal["import_batch_samples"]
    params: workflow.ImportBatchSamplesRequest


class ImportPreannotationsDraft(WebDraft):
    tool: Literal["import_preannotations"]
    params: datasets.ImportPreannotationsRequest


class ImportDialoguePackageDraft(WebDraft):
    tool: Literal["import_dialogue_package"]
    params: dialogue.ImportDialoguePackageRequest


class AssignAttemptDraft(WebDraft):
    tool: Literal["assign_attempt"]
    params: workflow.AssignAttemptRequest


class CancelWorkItemDraft(WebDraft):
    tool: Literal["cancel_work_item"]
    params: workflow.CancelWorkItemRequest


class CreateProjectExportDraft(WebDraft):
    tool: Literal["create_project_export"]
    params: DownloadParams


class MigrateProjectDataDraft(WebDraft):
    tool: Literal["migrate_project_data"]
    params: MigrateParams


class ClaimTaskDraft(WebDraft):
    tool: Literal["claim_task"]
    params: ClaimParams


class OpenReservedDraft(WebDraft):
    tool: Literal["open_reserved"]
    params: EmptyParams


class ReleaseClaimsDraft(WebDraft):
    tool: Literal["release_claims"]
    params: EmptyParams


class SaveAttemptCommand(WebDraft):
    tool: Literal["save_attempt_draft"]
    params: SaveParams


class SkipAttemptDraft(WebDraft):
    tool: Literal["skip_attempt"]
    params: SkipParams


class CreateTemplateDraft(WebDraft):
    tool: Literal["create_template"]
    params: templates.CreateTemplateRequest


class CreateTemplateVersionDraft(WebDraft):
    tool: Literal["create_template_version"]
    params: templates.CreateTemplateVersionRequest


class UpdateTemplateVersionDraft(WebDraft):
    tool: Literal["update_template_version"]
    params: templates.UpdateTemplateVersionRequest


class CreateFolderDraft(WebDraft):
    tool: Literal["create_folder"]
    params: datasets.CreateFolderRequest


class UpdateFolderDraft(WebDraft):
    tool: Literal["update_folder"]
    params: datasets.UpdateFolderRequest


class MoveFolderDraft(WebDraft):
    tool: Literal["move_folder"]
    params: MoveParams


class UpdateDatasetDraft(WebDraft):
    tool: Literal["update_dataset"]
    params: datasets.UpdateDatasetRequest


class DeriveDatasetCommand(WebDraft):
    tool: Literal["derive_dataset_draft"]
    params: EmptyParams


class ReviewDatasetCommand(WebDraft):
    tool: Literal["review_dataset_draft"]
    params: ReviewParams


class SaveItemCommand(WebDraft):
    tool: Literal["save_item_draft"]
    params: ItemParams


class CreateExportDraft(WebDraft):
    tool: Literal["create_export"]
    params: ExportParams


class CreateRunnerVersionDraft(WebDraft):
    tool: Literal["create_runner_version"]
    params: evaluation.CreateRunnerVersionRequest


class UpdateRunnerVersionDraft(WebDraft):
    tool: Literal["update_runner_version"]
    params: evaluation.CreateRunnerVersionRequest


class CreateModelVersionDraft(WebDraft):
    tool: Literal["create_model_version"]
    params: evaluation.CreateModelVersionRequest


type WebCommand = (
    ConfigureBatchStepsDraft
    | UpdateBatchStepDraft
    | ImportBatchSamplesDraft
    | ImportPreannotationsDraft
    | ImportDialoguePackageDraft
    | AssignAttemptDraft
    | CancelWorkItemDraft
    | CreateProjectExportDraft
    | MigrateProjectDataDraft
    | ClaimTaskDraft
    | OpenReservedDraft
    | ReleaseClaimsDraft
    | SaveAttemptCommand
    | SkipAttemptDraft
    | CreateTemplateDraft
    | CreateTemplateVersionDraft
    | UpdateTemplateVersionDraft
    | CreateFolderDraft
    | UpdateFolderDraft
    | MoveFolderDraft
    | UpdateDatasetDraft
    | DeriveDatasetCommand
    | ReviewDatasetCommand
    | SaveItemCommand
    | CreateExportDraft
    | CreateRunnerVersionDraft
    | UpdateRunnerVersionDraft
    | CreateModelVersionDraft
)

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import Field

from apps.api.schemas.workflow import BatchStepInput
from apps.api.db.serialization import CedarInputSchema, CedarSchema, DisplayId
from apps.api.enums.templates import (
    TemplateOwnership,
    TemplateRendererKey,
    TemplateVersionStatus,
)


class ValidationIssueResponse(CedarSchema):
    path: str
    code: str
    message: str


class CreateTemplateRequest(CedarInputSchema):
    name: str = Field(min_length=1, max_length=128)
    description: str = Field(default="", max_length=2000)
    renderer_key: TemplateRendererKey = TemplateRendererKey.FORM
    input_schema: dict[str, Any] = Field(default_factory=lambda: {"type": "object", "properties": {}})
    annotation_schema: dict[str, Any] = Field(default_factory=lambda: {"type": "object", "properties": {}})
    ui_schema: dict[str, Any] = Field(default_factory=lambda: {"items": []})


class UpdateTemplateVersionRequest(CedarInputSchema):
    input_schema: dict[str, Any]
    annotation_schema: dict[str, Any]
    ui_schema: dict[str, Any]


class CreateTemplateVersionRequest(CedarInputSchema):
    renderer_key: TemplateRendererKey = TemplateRendererKey.FORM
    input_schema: dict[str, Any] = Field(default_factory=lambda: {"type": "object", "properties": {}})
    annotation_schema: dict[str, Any] = Field(default_factory=lambda: {"type": "object", "properties": {}})
    ui_schema: dict[str, Any] = Field(default_factory=lambda: {"items": []})


class ValidateSampleRequest(CedarInputSchema):
    input: dict[str, Any]
    annotation: dict[str, Any] | None = None


class ValidateSampleResponse(CedarSchema):
    valid: bool
    issues: list[ValidationIssueResponse]


class TemplateVersionResponse(CedarSchema):
    display_id: DisplayId
    id: UUID
    template_id: UUID
    version: int
    status: TemplateVersionStatus
    renderer_key: TemplateRendererKey
    input_schema: dict[str, Any]
    annotation_schema: dict[str, Any]
    ui_schema: dict[str, Any]
    schema_digest: str
    component_registry_version: str
    published_at: datetime | None
    created_at: datetime


class TemplateResponse(CedarSchema):
    display_id: DisplayId
    id: UUID
    data_type: UUID
    workspace_id: UUID | None
    ownership: TemplateOwnership
    name: str
    description: str
    versions: list[TemplateVersionResponse]


class CreateProjectRequest(CedarInputSchema):
    name: str = Field(min_length=1, max_length=128)
    description: str = Field(default="", max_length=2000)


class UpdateProjectRequest(CedarInputSchema):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    description: str | None = Field(default=None, max_length=2000)


class ProjectResponse(CedarSchema):
    display_id: DisplayId
    id: UUID
    workspace_id: UUID
    name: str
    description: str
    created_at: datetime


class CreateBatchRequest(CedarInputSchema):
    name: str = Field(min_length=1, max_length=128)
    template_version_id: UUID


class CreateWorkflowBatchRequest(CreateBatchRequest):
    steps: list[BatchStepInput] | None = Field(default=None, min_length=1)


class BatchResponse(CedarSchema):
    display_id: DisplayId
    id: UUID
    workspace_id: UUID
    project_id: UUID
    name: str
    template_id: UUID
    template_version_id: UUID
    template_version: int
    schema_digest: str
    created_at: datetime

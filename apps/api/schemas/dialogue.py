from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import Field

from apps.api.db.serialization import CedarInputSchema, CedarSchema


class DialogueIssueResponse(CedarSchema):
    path: str
    code: str
    message: str
    source_id: str | None = None


class ValidateDialogueGraphRequest(CedarInputSchema):
    graph: dict[str, Any]


class ValidateDialogueGraphResponse(CedarSchema):
    valid: bool
    canonical_digest: str | None = None
    issues: list[DialogueIssueResponse]


class DiffDialogueGraphsRequest(CedarInputSchema):
    left: dict[str, Any]
    right: dict[str, Any]


class DiffDialogueGraphsResponse(CedarSchema):
    identical: bool
    left_digest: str
    right_digest: str
    differences: list[str]


class GraphRevisionResponse(CedarSchema):
    revision_id: UUID
    workspace_id: UUID
    schema_version: int
    template_id: UUID
    template_version_id: UUID
    canonical_digest: str
    graph_snapshot: dict[str, Any]
    created_at: datetime


class ImportDialoguePackageRequest(CedarInputSchema):
    mode: Literal["full_package", "openai_jsonl"] = "full_package"
    content: str = Field(min_length=1)


class ImportedDialogueItemResponse(CedarSchema):
    sample_key: str
    work_item_id: UUID
    source_item_id: UUID
    baseline_revision_id: UUID
    canonical_digest: str


class ExportDialogueRequest(CedarInputSchema):
    revision_ids: list[UUID] = Field(min_length=1)


class ExportDialogueResponse(CedarSchema):
    manifest: dict[str, Any]
    samples_jsonl: str
    conversations_jsonl: str

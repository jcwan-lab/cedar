"""Validate and persist an immutable, template-bound annotation revision."""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from apps.api.core.errors import CedarError, TemplateError
from apps.api.db.models.dialogue import GraphRevision
from apps.api.db.models.templates import TemplateVersion
from apps.api.db.models.workflow import AnnotationRevision
from apps.api.enums.templates import TemplateErrorCode, TemplateRendererKey
from packages.contracts.dialogue import compute_graph_digest, validate_dialogue_graph
from packages.contracts.templates import validate_sample_payload


def create_annotation_revision(
    db: Session, *, workspace_id: UUID, source_item_id: UUID, version: TemplateVersion,
    payload: dict[str, Any], previous_revision_id: UUID | None, author_id: UUID | None, current: datetime,
) -> AnnotationRevision:
    is_dialogue_graph = version.renderer_key == TemplateRendererKey.DIALOGUE_GRAPH.value
    dialogue_graph: dict[str, Any] | None = None
    if is_dialogue_graph:
        dialogue_graph = payload["graph"] if isinstance(payload.get("graph"), dict) else payload
        graph_issues = validate_dialogue_graph(dialogue_graph)
        if graph_issues:
            raise CedarError(
                422,
                "dialogue.graph_invalid",
                "Dialogue graph failed validation",
                details=[i.to_dict() for i in graph_issues],
            )
    else:
        issues = validate_sample_payload(
            input_schema={"type": "object", "properties": {}},
            annotation_schema=version.annotation_schema,
            input_payload={},
            annotation_payload=payload,
        )
        if issues:
            raise TemplateError(
                422,
                TemplateErrorCode.SAMPLE_VALIDATION_FAILED,
                "Annotation payload failed template validation",
                details=[i.to_dict() for i in issues],
            )

    revision = AnnotationRevision(
        workspace_id=workspace_id,
        source_item_id=source_item_id,
        template_version_id=version.id,
        payload={"graph_revision_ref": True} if is_dialogue_graph else dict(payload),
        previous_revision_id=previous_revision_id,
        author_id=author_id,
        created_at=current,
    )
    db.add(revision)
    db.flush()

    if is_dialogue_graph and dialogue_graph is not None:
        db.add(
            GraphRevision(
                revision_id=revision.id,
                workspace_id=workspace_id,
                schema_version=int(dialogue_graph["schema_version"]),
                template_id=version.template_id,
                template_version_id=version.id,
                graph_snapshot=dict(dialogue_graph),
                canonical_digest=compute_graph_digest(dialogue_graph),
                created_at=current,
            )
        )
        db.flush()

    return revision

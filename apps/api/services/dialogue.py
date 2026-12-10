"""Dialogue graph validation, transactional package import, revision lookup, and dual export (G1-G5)."""

from datetime import datetime, timezone
import hashlib
import json
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from apps.api.core.errors import CedarError, WorkflowError
from apps.api.db.models.dialogue import GraphRevision
from apps.api.db.models.templates import Batch, TemplateVersion
from apps.api.db.models.workflow import (
    AnnotationRevision,
    BatchStep,
    SourceItem,
    StepAttempt,
    WorkItem,
)
from apps.api.enums.templates import TemplateRendererKey
from apps.api.enums.workflow import StepAttemptStatus, WorkItemLifecycle, WorkflowErrorCode
from apps.api.schemas.dialogue import (
    DialogueIssueResponse,
    DiffDialogueGraphsResponse,
    ExportDialogueResponse,
    GraphRevisionResponse,
    ImportedDialogueItemResponse,
    ValidateDialogueGraphResponse,
)
from packages.contracts.dialogue import (
    compute_graph_digest,
    diff_dialogue_graphs,
    export_dialogue_exchange_package,
    parse_openai_jsonl_to_dialogue_graphs,
    validate_dialogue_graph,
)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def extract_dialogue_graph(payload: dict[str, Any]) -> dict[str, Any]:
    if "graph" in payload and isinstance(payload["graph"], dict):
        return payload["graph"]
    return payload


def validate_dialogue_payload(graph: dict[str, Any]) -> ValidateDialogueGraphResponse:
    issues = validate_dialogue_graph(graph)
    if issues:
        return ValidateDialogueGraphResponse(
            valid=False,
            canonical_digest=None,
            issues=[DialogueIssueResponse(**i.to_dict()) for i in issues],
        )
    return ValidateDialogueGraphResponse(
        valid=True,
        canonical_digest=compute_graph_digest(graph),
        issues=[],
    )


def diff_dialogue_payloads(left: dict[str, Any], right: dict[str, Any]) -> DiffDialogueGraphsResponse:
    differences = diff_dialogue_graphs(left, right)
    return DiffDialogueGraphsResponse(
        identical=len(differences) == 0,
        left_digest=compute_graph_digest(left),
        right_digest=compute_graph_digest(right),
        differences=differences,
    )


def get_graph_revision(db: Session, workspace_id: UUID, revision_id: UUID) -> GraphRevisionResponse:
    row = db.scalar(
        select(GraphRevision).where(
            GraphRevision.revision_id == revision_id,
            GraphRevision.workspace_id == workspace_id,
        )
    )
    if row is None:
        raise CedarError(404, "dialogue.revision_not_found", "Dialogue graph revision not found")
    return GraphRevisionResponse(
        revision_id=row.revision_id,
        workspace_id=row.workspace_id,
        schema_version=row.schema_version,
        template_id=row.template_id,
        template_version_id=row.template_version_id,
        canonical_digest=row.canonical_digest,
        graph_snapshot=dict(row.graph_snapshot),
        created_at=row.created_at,
    )


def import_dialogue_package_to_batch(
    db: Session,
    *,
    workspace_id: UUID,
    batch_id: UUID,
    actor_user_id: UUID,
    mode: str,
    content: str,
) -> list[ImportedDialogueItemResponse]:
    """Transactionally import full cedar-exchange-v1 samples.jsonl or OpenAI conversations.jsonl into a batch (G3/G4).

    Any invalid graph rolls back the entire batch import so no partial graphs remain in DB.
    """
    batch = db.scalar(select(Batch).where(Batch.id == batch_id, Batch.workspace_id == workspace_id))
    if batch is None:
        raise WorkflowError(404, WorkflowErrorCode.BATCH_NOT_FOUND, "Batch not found")

    version = db.get(TemplateVersion, batch.template_version_id)
    if version is None or version.renderer_key != TemplateRendererKey.DIALOGUE_GRAPH.value:
        raise CedarError(422, "dialogue.incompatible_batch_template", "Batch does not use a Dialogue graph template")

    first_step = db.scalar(
        select(BatchStep).where(BatchStep.batch_id == batch.id).order_by(BatchStep.step_order.asc()).limit(1)
    )
    if first_step is None:
        raise WorkflowError(409, WorkflowErrorCode.INVALID_STEP_CONFIG, "Configure batch steps before importing")

    parsed_entries: list[tuple[str, dict[str, Any], dict[str, Any]]] = []
    if mode == "full_package":
        for line_no, raw in enumerate(content.splitlines(), start=1):
            stripped = raw.strip()
            if not stripped:
                continue
            try:
                record = json.loads(stripped)
            except ValueError as exc:
                raise CedarError(
                    422,
                    "dialogue.invalid_jsonl",
                    f"Invalid JSON on line {line_no}",
                    details=[{"path": f"line[{line_no}]", "code": "dialogue.invalid_jsonl", "message": str(exc)}],
                ) from exc
            if not isinstance(record, dict):
                raise CedarError(422, "dialogue.invalid_jsonl", f"Line {line_no} must be a JSON object")
            sample_key = str(record.get("sample_key") or f"line-{line_no}")
            input_payload = record.get("input") if isinstance(record.get("input"), dict) else {}
            annotation = record.get("annotation") if isinstance(record.get("annotation"), dict) else {}
            graph = extract_dialogue_graph(annotation)
            parsed_entries.append((sample_key, input_payload, graph))
    elif mode == "openai_jsonl":
        try:
            linear_graphs = parse_openai_jsonl_to_dialogue_graphs(content)
        except (ValueError, KeyError, TypeError) as exc:
            raise CedarError(422, "dialogue.invalid_jsonl", f"Invalid OpenAI JSONL: {exc}") from exc
        for sample_key, graph in linear_graphs:
            parsed_entries.append((sample_key, {"conversation_id": sample_key}, graph))
    else:
        raise CedarError(422, "dialogue.invalid_import_mode", f"Unsupported import mode '{mode}'")

    if not parsed_entries:
        raise CedarError(422, "dialogue.empty_import", "Import content contains no dialogue samples")

    # Validate every graph before committing; any error rolls back transaction cleanly (G3)
    now = _utcnow()
    imported: list[ImportedDialogueItemResponse] = []
    try:
        for idx, (sample_key, input_payload, graph) in enumerate(parsed_entries):
            issues = validate_dialogue_graph(graph)
            if issues:
                raise CedarError(
                    422,
                    "dialogue.graph_invalid",
                    f"Dialogue graph validation failed for sample '{sample_key}'",
                    details=[
                        {**i.to_dict(), "sample_key": sample_key, "sample_index": idx}
                        for i in issues
                    ],
                )

            digest = compute_graph_digest(graph)
            normalized_input = dict(input_payload)
            normalized_input.setdefault("conversation_id", sample_key)
            input_digest = hashlib.sha256(
                json.dumps(normalized_input, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
            ).hexdigest()

            src = SourceItem(
                workspace_id=workspace_id,
                batch_id=batch.id,
                stable_sample_key=sample_key,
                template_version_id=batch.template_version_id,
                input_payload=normalized_input,
                input_artifact_digest=input_digest,
            )
            db.add(src)
            db.flush()

            baseline_rev = AnnotationRevision(
                workspace_id=workspace_id,
                source_item_id=src.id,
                template_version_id=batch.template_version_id,
                payload={"graph_revision_ref": True},
                previous_revision_id=None,
                author_id=actor_user_id,
                created_at=now,
            )
            db.add(baseline_rev)
            db.flush()

            db.add(
                GraphRevision(
                    revision_id=baseline_rev.id,
                    workspace_id=workspace_id,
                    schema_version=int(graph["schema_version"]),
                    template_id=batch.template_id,
                    template_version_id=batch.template_version_id,
                    graph_snapshot=dict(graph),
                    canonical_digest=digest,
                    created_at=now,
                )
            )

            wi = WorkItem(
                workspace_id=workspace_id,
                batch_id=batch.id,
                source_item_id=src.id,
                lifecycle=WorkItemLifecycle.ACTIVE.value,
            )
            db.add(wi)
            db.flush()

            attempt = StepAttempt(
                workspace_id=workspace_id,
                batch_id=batch.id,
                work_item_id=wi.id,
                step_id=first_step.id,
                round=1,
                status=StepAttemptStatus.READY.value,
                input_revision_id=baseline_rev.id,
            )
            db.add(attempt)
            db.flush()

            imported.append(
                ImportedDialogueItemResponse(
                    sample_key=sample_key,
                    work_item_id=wi.id,
                    source_item_id=src.id,
                    baseline_revision_id=baseline_rev.id,
                    canonical_digest=digest,
                )
            )
        db.commit()
    except Exception:
        db.rollback()
        raise

    return imported


def export_dialogue_revisions(
    db: Session,
    workspace_id: UUID,
    revision_ids: list[UUID],
) -> ExportDialogueResponse:
    """Export one or more immutable Dialogue GraphRevisions as cedar-exchange-v1 + OpenAI JSONL (G4/G5)."""
    samples: list[tuple[str, dict[str, Any], dict[str, Any]]] = []
    for rev_id in revision_ids:
        row = db.execute(
            select(GraphRevision, AnnotationRevision, SourceItem)
            .join(AnnotationRevision, AnnotationRevision.id == GraphRevision.revision_id)
            .join(SourceItem, SourceItem.id == AnnotationRevision.source_item_id)
            .where(GraphRevision.revision_id == rev_id, GraphRevision.workspace_id == workspace_id)
        ).one_or_none()
        if row is None:
            raise CedarError(404, "dialogue.revision_not_found", f"Dialogue revision '{rev_id}' not found")
        graph_rev, _ann_rev, src_item = row
        samples.append((src_item.stable_sample_key, dict(src_item.input_payload), dict(graph_rev.graph_snapshot)))

    pkg = export_dialogue_exchange_package(samples)
    return ExportDialogueResponse(
        manifest=pkg["manifest"],
        samples_jsonl=pkg["samples_jsonl"],
        conversations_jsonl=pkg["conversations_jsonl"],
    )

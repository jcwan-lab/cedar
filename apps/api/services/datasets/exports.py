"""Training export with reverse mapping and JSONL/CSV pre-annotation import with split multi-audio (D4, D5)."""

from datetime import datetime, timezone
import hashlib
import json
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from apps.api.core.errors import DatasetError, TemplateError, WorkflowError
from apps.api.core.storage import get_object_storage
from apps.api.db.models.datasets import Dataset, DatasetVersion, ExportRecord, VersionMember
from apps.api.db.models.dialogue import GraphRevision
from apps.api.db.models.templates import Batch, TemplateVersion
from apps.api.db.models.workflow import (
    AnnotationRevision,
    BatchStep,
    SourceItem,
    StepAttempt,
    WorkItem,
)
from apps.api.enums.datasets import DatasetErrorCode, ExportFormat, ExportStatus
from apps.api.enums.templates import TemplateErrorCode, TemplateRendererKey
from apps.api.enums.workflow import StepAttemptStatus, WorkItemLifecycle, WorkflowErrorCode
from apps.api.schemas.datasets import (
    ExportRecordResponse,
    ImportedPreannotationItemResponse,
)
from apps.api.services.datasets.folders import assert_folder_access
from packages.contracts.datasets import (
    EXPORTER_VERSION,
    apply_reverse_export_mapping,
    parse_and_map_import_rows,
)
from packages.contracts.templates import validate_sample_payload


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _to_export_response(
    record: ExportRecord,
    *,
    include_download_url: bool = False,
) -> ExportRecordResponse:
    url: str | None = None
    expires_at: datetime | None = None
    if include_download_url and record.artifact_storage_key and record.status == ExportStatus.READY.value:
        presigned = get_object_storage().presign_download(record.artifact_storage_key)
        url = presigned.url
        expires_at = presigned.expires_at
    return ExportRecordResponse(
        id=record.id,
        workspace_id=record.workspace_id,
        dataset_version_id=record.dataset_version_id,
        recipe_name=record.recipe_name,
        export_format=ExportFormat(record.export_format),
        field_mapping=dict(record.field_mapping),
        transforms=dict(record.transforms),
        exporter_version=record.exporter_version,
        notes=record.notes,
        status=ExportStatus(record.status),
        artifact_storage_key=record.artifact_storage_key,
        artifact_digest=record.artifact_digest,
        manifest_digest=record.manifest_digest,
        download_url=url,
        download_expires_at=expires_at,
        created_at=record.created_at,
        completed_at=record.completed_at,
    )


def create_training_export(
    db: Session,
    *,
    workspace_id: UUID,
    user_id: UUID,
    dataset_version_id: UUID,
    recipe_name: str,
    export_format: ExportFormat,
    field_mapping: dict[str, Any],
    transforms: dict[str, Any],
    notes: str = "",
) -> ExportRecordResponse:
    """Create training export from frozen DatasetVersion with reverse field mapping -> local S3 storage (D4)."""
    row = db.execute(
        select(DatasetVersion, Dataset)
        .join(Dataset, Dataset.id == DatasetVersion.dataset_id)
        .where(DatasetVersion.id == dataset_version_id, DatasetVersion.workspace_id == workspace_id)
    ).one_or_none()
    if row is None:
        raise DatasetError(404, DatasetErrorCode.VERSION_NOT_FOUND, "Dataset version not found")
    version, ds = row
    assert_folder_access(db, workspace_id, user_id, ds.folder_id)

    vms = list(
        db.execute(
            select(VersionMember, SourceItem, AnnotationRevision, TemplateVersion)
            .join(SourceItem, SourceItem.id == VersionMember.source_item_id)
            .join(AnnotationRevision, AnnotationRevision.id == VersionMember.accepted_revision_id)
            .join(TemplateVersion, TemplateVersion.id == VersionMember.template_version_id)
            .where(VersionMember.version_id == version.id)
            .order_by(VersionMember.stable_sample_key.asc())
        ).all()
    )

    canonical_records: list[dict[str, Any]] = []
    for vm, src, rev, tv in vms:
        if tv.renderer_key == TemplateRendererKey.DIALOGUE_GRAPH.value:
            graph_rev = db.get(GraphRevision, rev.id)
            ann_obj: dict[str, Any] = {"graph": dict(graph_rev.graph_snapshot)} if graph_rev else dict(rev.payload)
        else:
            ann_obj = dict(rev.payload)
        canonical_records.append(
            {
                "sample_key": vm.stable_sample_key,
                "template_id": str(version.template_id),
                "template_version": str(tv.version),
                "revision_id": str(vm.accepted_revision_id),
                "input": dict(src.input_payload),
                "annotation": ann_obj,
            }
        )

    fmt_str = "jsonl" if export_format == ExportFormat.CEDAR_EXCHANGE_V1 else export_format.value
    rendered = apply_reverse_export_mapping(
        records=canonical_records,
        export_format=fmt_str,
        field_mapping=field_mapping,
    )

    record = ExportRecord(
        workspace_id=workspace_id,
        dataset_version_id=version.id,
        requested_by=user_id,
        recipe_name=recipe_name,
        export_format=export_format.value,
        field_mapping=dict(field_mapping),
        transforms=dict(transforms),
        exporter_version=EXPORTER_VERSION,
        notes=notes,
        status=ExportStatus.PENDING.value,
        manifest_digest=version.manifest_digest,
    )
    db.add(record)
    db.flush()

    ext = "csv" if export_format == ExportFormat.CSV else "jsonl"
    content_type = "text/csv; charset=utf-8" if ext == "csv" else "application/x-ndjson; charset=utf-8"
    storage_key = f"workspaces/{workspace_id}/exports/{record.id}/dataset-v{version.version_number}.{ext}"
    meta = get_object_storage().put_object(storage_key, rendered.encode("utf-8"), content_type=content_type)

    record.artifact_storage_key = meta.key
    record.artifact_digest = meta.sha256
    record.status = ExportStatus.READY.value
    record.completed_at = _utcnow()
    db.commit()
    return _to_export_response(record, include_download_url=True)


def get_export_record(
    db: Session,
    *,
    workspace_id: UUID,
    user_id: UUID,
    export_id: UUID,
) -> ExportRecordResponse:
    """Re-verify source folder access before returning record & issuing a fresh presigned URL (A2/D4)."""
    row = db.execute(
        select(ExportRecord, DatasetVersion, Dataset)
        .join(DatasetVersion, DatasetVersion.id == ExportRecord.dataset_version_id)
        .join(Dataset, Dataset.id == DatasetVersion.dataset_id)
        .where(ExportRecord.id == export_id, ExportRecord.workspace_id == workspace_id)
    ).one_or_none()
    if row is None:
        raise DatasetError(404, DatasetErrorCode.EXPORT_NOT_FOUND, "Export record not found")
    record, _version, ds = row
    assert_folder_access(db, workspace_id, user_id, ds.folder_id)
    return _to_export_response(record, include_download_url=True)


def import_mapped_preannotations_to_batch(
    db: Session,
    *,
    workspace_id: UUID,
    batch_id: UUID,
    actor_user_id: UUID,
    file_format: str,
    content: str,
    sample_key_field: str,
    input_mapping: dict[str, Any],
    annotation_mapping: dict[str, Any],
    media_assets: dict[str, dict[str, Any]] | None = None,
    preview_only: bool = False,
) -> list[ImportedPreannotationItemResponse]:
    """Import JSONL or CSV (with explicit split for multi-audio) into a batch with pre-annotation echo (D5)."""
    batch = db.scalar(select(Batch).where(Batch.id == batch_id, Batch.workspace_id == workspace_id))
    if batch is None:
        raise WorkflowError(404, WorkflowErrorCode.BATCH_NOT_FOUND, "Batch not found")

    version = db.get(TemplateVersion, batch.template_version_id)
    if version is None:
        raise TemplateError(404, TemplateErrorCode.VERSION_NOT_FOUND, "Template version not found")

    first_step = db.scalar(
        select(BatchStep).where(BatchStep.batch_id == batch.id).order_by(BatchStep.step_order.asc()).limit(1)
    )
    if first_step is None:
        raise WorkflowError(409, WorkflowErrorCode.INVALID_STEP_CONFIG, "Configure batch steps before importing")

    try:
        mapped_rows = parse_and_map_import_rows(
            file_format=file_format,
            content=content,
            sample_key_field=sample_key_field,
            input_mapping=input_mapping,
            annotation_mapping=annotation_mapping,
            media_lookup=media_assets,
        )
    except ValueError as exc:
        raise DatasetError(422, DatasetErrorCode.IMPORT_MAPPING_INVALID, str(exc)) from exc

    # Validate every mapped row against frozen template schemas
    validation_errors: list[dict[str, Any]] = []
    for idx, row in enumerate(mapped_rows, start=1):
        issues = validate_sample_payload(
            input_schema=version.input_schema,
            annotation_schema=version.annotation_schema,
            input_payload=row["input_payload"],
            annotation_payload=row["annotation_payload"],
        )
        for issue in issues:
            validation_errors.append(
                {
                    "row": idx,
                    "sample_key": row["stable_sample_key"],
                    "path": issue.path,
                    "code": issue.code.value,
                    "message": issue.message,
                }
            )
    if validation_errors:
        raise TemplateError(
            422,
            TemplateErrorCode.SAMPLE_VALIDATION_FAILED,
            "Mapped pre-annotation rows failed template validation",
            details=validation_errors,
        )

    if preview_only:
        return [
            ImportedPreannotationItemResponse(
                stable_sample_key=r["stable_sample_key"],
                input_payload=r["input_payload"],
                annotation_payload=r["annotation_payload"],
            )
            for r in mapped_rows
        ]

    now = _utcnow()
    results: list[ImportedPreannotationItemResponse] = []
    for row in mapped_rows:
        input_digest = hashlib.sha256(
            json.dumps(row["input_payload"], sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        ).hexdigest()
        src = SourceItem(
            workspace_id=workspace_id,
            batch_id=batch.id,
            stable_sample_key=row["stable_sample_key"],
            template_version_id=batch.template_version_id,
            input_payload=row["input_payload"],
            input_artifact_digest=input_digest,
        )
        db.add(src)
        db.flush()

        baseline_rev_id: UUID | None = None
        if row["annotation_payload"] is not None:
            baseline = AnnotationRevision(
                workspace_id=workspace_id,
                source_item_id=src.id,
                template_version_id=batch.template_version_id,
                payload=row["annotation_payload"],
                previous_revision_id=None,
                author_id=actor_user_id,
                created_at=now,
            )
            db.add(baseline)
            db.flush()
            baseline_rev_id = baseline.id

        wi = WorkItem(
            workspace_id=workspace_id,
            batch_id=batch.id,
            source_item_id=src.id,
            lifecycle=WorkItemLifecycle.ACTIVE.value,
        )
        db.add(wi)
        db.flush()

        db.add(
            StepAttempt(
                workspace_id=workspace_id,
                batch_id=batch.id,
                work_item_id=wi.id,
                step_id=first_step.id,
                round=1,
                status=StepAttemptStatus.READY.value,
                input_revision_id=baseline_rev_id,
            )
        )
        results.append(
            ImportedPreannotationItemResponse(
                stable_sample_key=row["stable_sample_key"],
                input_payload=row["input_payload"],
                annotation_payload=row["annotation_payload"],
                work_item_id=wi.id,
                baseline_revision_id=baseline_rev_id,
            )
        )

    db.commit()
    return results

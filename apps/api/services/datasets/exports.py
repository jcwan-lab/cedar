"""Async training export with reverse mapping and JSONL/CSV pre-annotation import with split multi-audio (D4, D5)."""

from datetime import datetime, timezone
import hashlib
import json
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from apps.api.core.errors import AccessError, DatasetError, TemplateError, WorkflowError
from apps.api.core.storage import get_object_storage
from apps.api.db.models.access import User
from apps.api.db.models.datasets import Dataset, DatasetVersion, ExportRecord, VersionMember
from apps.api.db.models.dialogue import GraphRevision
from apps.api.db.models.jobs import BackgroundJob
from apps.api.db.models.templates import Batch, TemplateVersion
from apps.api.db.models.workflow import (
    AnnotationRevision,
    BatchStep,
    SourceItem,
    StepAttempt,
    WorkItem,
)
from apps.api.enums.access import AccessErrorCode, ModuleKey
from apps.api.enums.datasets import DatasetErrorCode, ExportFormat, ExportStatus
from apps.api.enums.jobs import JobEventLevel
from apps.api.enums.templates import TemplateErrorCode, TemplateRendererKey
from apps.api.enums.workflow import StepAttemptStatus, WorkItemLifecycle, WorkflowErrorCode
from apps.api.schemas.datasets import (
    ExportRecordResponse,
    ImportedPreannotationItemResponse,
)
from apps.api.services.access import assert_workspace_module_access
from apps.api.services.datasets.archive import (
    annotate_archive_paths,
    build_export_zip,
    collect_workspace_attachments,
)
from apps.api.services.datasets.folders import assert_folder_access, get_accessible_folder_ids
from apps.api.services.jobs import enqueue_job, report_job_progress, workspace_scope_key
from packages.contracts.datasets import (
    EXPORTER_VERSION,
    apply_reverse_export_mapping,
    parse_and_map_import_rows,
)
from packages.contracts.templates import validate_sample_payload

DATASET_EXPORT_TASK = "datasets.export.build"


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _to_export_response(
    record: ExportRecord,
    *,
    include_download_url: bool = False,
    username: str | None = None,
    progress_percent: int | None = None,
) -> ExportRecordResponse:
    url: str | None = None
    expires_at: datetime | None = None
    if include_download_url and record.artifact_storage_key and record.status == ExportStatus.READY.value:
        presigned = get_object_storage().presign_download(record.artifact_storage_key)
        url = presigned.url
        expires_at = presigned.expires_at
    if progress_percent is None:
        progress_percent = 100 if record.status == ExportStatus.READY.value else 0
    return ExportRecordResponse(
        display_id=record.display_id,
        id=record.id,
        workspace_id=record.workspace_id,
        dataset_version_id=record.dataset_version_id,
        requested_by=record.requested_by,
        requested_by_username=username,
        recipe_name=record.recipe_name,
        export_format=ExportFormat(record.export_format),
        include_attachments=bool(record.include_attachments),
        attachment_count=int(record.attachment_count or 0),
        field_mapping=dict(record.field_mapping),
        transforms=dict(record.transforms),
        exporter_version=record.exporter_version,
        notes=record.notes,
        status=ExportStatus(record.status),
        artifact_storage_key=record.artifact_storage_key,
        artifact_digest=record.artifact_digest,
        manifest_digest=record.manifest_digest,
        error_message=record.error_message,
        job_id=record.job_id,
        progress_percent=progress_percent,
        download_url=url,
        download_expires_at=expires_at,
        created_at=record.created_at,
        completed_at=record.completed_at,
    )


def _hydrate_export_responses(
    db: Session,
    records: list[ExportRecord],
    *,
    include_download_url: bool = True,
) -> list[ExportRecordResponse]:
    if not records:
        return []
    user_ids = {r.requested_by for r in records if r.requested_by is not None}
    user_map = (
        {u.id: u.username for u in db.scalars(select(User).where(User.id.in_(user_ids))).all()}
        if user_ids
        else {}
    )
    job_ids = {r.job_id for r in records if r.job_id is not None}
    job_progress_map = (
        {j.id: j.progress_percent for j in db.scalars(select(BackgroundJob).where(BackgroundJob.id.in_(job_ids))).all()}
        if job_ids
        else {}
    )
    return [
        _to_export_response(
            r,
            include_download_url=include_download_url,
            username=user_map.get(r.requested_by) if r.requested_by else None,
            progress_percent=(
                job_progress_map.get(r.job_id)
                if r.job_id and r.job_id in job_progress_map
                else (100 if r.status == ExportStatus.READY.value else 0)
            ),
        )
        for r in records
    ]


def create_training_export(
    db: Session,
    *,
    workspace_id: UUID,
    user_id: UUID,
    dataset_version_id: UUID,
    recipe_name: str,
    export_format: ExportFormat,
    include_attachments: bool = True,
    field_mapping: dict[str, Any],
    transforms: dict[str, Any],
    notes: str = "",
) -> ExportRecordResponse:
    """Enqueue an asynchronous training export from a frozen DatasetVersion (D4)."""
    row = db.execute(
        select(DatasetVersion, Dataset)
        .join(Dataset, Dataset.id == DatasetVersion.dataset_id)
        .where(DatasetVersion.id == dataset_version_id, DatasetVersion.workspace_id == workspace_id)
    ).one_or_none()
    if row is None:
        raise DatasetError(404, DatasetErrorCode.VERSION_NOT_FOUND, "Dataset version not found")
    version, ds = row
    assert_folder_access(db, workspace_id, user_id, ds.folder_id)

    record = ExportRecord(
        workspace_id=workspace_id,
        dataset_version_id=version.id,
        requested_by=user_id,
        recipe_name=recipe_name,
        export_format=export_format.value,
        include_attachments=include_attachments,
        attachment_count=0,
        field_mapping=dict(field_mapping),
        transforms=dict(transforms),
        exporter_version=EXPORTER_VERSION,
        notes=notes,
        status=ExportStatus.PENDING.value,
        manifest_digest=version.manifest_digest,
    )
    db.add(record)
    db.flush()

    att_label = "+attachments" if include_attachments else "metadata-only"
    job, _ = enqueue_job(
        db,
        scope_key=workspace_scope_key(workspace_id),
        task_name=DATASET_EXPORT_TASK,
        idempotency_key=f"dataset-export:{record.id}",
        subject_type="export_record",
        subject_id=str(record.id),
        actor_user_id=user_id,
        title=f"Dataset Export ({export_format.value.upper()} ZIP, {att_label}): {recipe_name}",
        payload={
            "workspace_id": str(workspace_id),
            "export_id": str(record.id),
            "dataset_version_id": str(version.id),
            "dataset_name": ds.name,
            "version_number": version.version_number,
            "include_attachments": include_attachments,
        },
        max_attempts=2,
        commit=False,
    )
    record.job_id = job.id
    db.commit()
    return _hydrate_export_responses(db, [record], include_download_url=True)[0]


def execute_training_export_job(
    db: Session,
    job_id: UUID,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """Execute a queued dataset training export job and persist artifact + timeline logs."""
    export_id = UUID(str(payload["export_id"]))
    record = db.get(ExportRecord, export_id)
    if record is None:
        raise DatasetError(404, DatasetErrorCode.EXPORT_NOT_FOUND, "Export record not found")

    version = db.get(DatasetVersion, record.dataset_version_id)
    if version is None:
        record.status = ExportStatus.FAILED.value
        record.error_message = "Dataset version not found"
        record.completed_at = _utcnow()
        db.commit()
        raise DatasetError(404, DatasetErrorCode.VERSION_NOT_FOUND, "Dataset version not found")

    try:
        ds = db.get(Dataset, version.dataset_id)
        if ds is None:
            raise DatasetError(404, DatasetErrorCode.DATASET_NOT_FOUND, "Dataset not found")

        # Re-verify requester's active status, module grants, and source folder access BEFORE generating/uploading artifacts
        requester = db.get(User, record.requested_by) if record.requested_by is not None else None
        if requester is None or not requester.is_active:
            raise AccessError(403, AccessErrorCode.SESSION_INVALID, "Export requester is inactive or removed")
        assert_workspace_module_access(db, requester.id, record.workspace_id, ModuleKey.DATASETS)
        assert_workspace_module_access(db, requester.id, record.workspace_id, ModuleKey.EXPORTS)
        assert_folder_access(db, record.workspace_id, requester.id, ds.folder_id)

        record.status = ExportStatus.RUNNING.value
        record.error_message = None
        db.commit()

        report_job_progress(
            db,
            job_id,
            progress_percent=15,
            stage="loading",
            message=f"Loading frozen members for dataset version v{version.version_number}...",
        )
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

        attachments = []
        path_by_key: dict[str, str] = {}
        if record.include_attachments:
            report_job_progress(
                db,
                job_id,
                progress_percent=35,
                stage="attachments",
                message="Collecting referenced media attachments (audio, etc.)...",
            )
            attachments, missing_keys, path_by_key = collect_workspace_attachments(
                workspace_id=record.workspace_id,
                payloads=[{"input": r["input"], "annotation": r["annotation"]} for r in canonical_records],
            )
            if missing_keys:
                report_job_progress(
                    db,
                    job_id,
                    progress_percent=42,
                    stage="attachments",
                    message=f"Collected {len(attachments)} attachment(s); {len(missing_keys)} reference(s) were not found in object storage",
                    level=JobEventLevel.WARNING,
                    details={"missing_keys": missing_keys[:20]},
                )
            if path_by_key:
                canonical_records = [annotate_archive_paths(r, path_by_key) for r in canonical_records]

        export_format = ExportFormat(record.export_format)
        report_job_progress(
            db,
            job_id,
            progress_percent=55,
            stage="mapping",
            message=f"Rendering {len(canonical_records)} sample(s) as {export_format.value.upper()}...",
            details={
                "row_count": len(canonical_records),
                "export_format": export_format.value,
                "include_attachments": record.include_attachments,
                "attachment_count": len(attachments),
            },
        )
        fmt_str = "jsonl" if export_format == ExportFormat.CEDAR_EXCHANGE_V1 else export_format.value
        rendered = apply_reverse_export_mapping(
            records=canonical_records,
            export_format=fmt_str,
            field_mapping=dict(record.field_mapping or {}),
        )

        ext = "csv" if export_format == ExportFormat.CSV else "jsonl"
        data_filename = f"dataset-v{version.version_number}.{ext}"
        zip_filename = f"dataset-v{version.version_number}.zip"

        report_job_progress(
            db,
            job_id,
            progress_percent=75,
            stage="packaging",
            message=(
                f"Packaging {data_filename} + {len(attachments)} attachment(s) into {zip_filename}..."
                if record.include_attachments
                else f"Packaging {data_filename} into {zip_filename} (without attachments)..."
            ),
        )
        zip_bytes = build_export_zip(
            data_filename=data_filename,
            data_bytes=rendered.encode("utf-8"),
            attachments=attachments if record.include_attachments else [],
        )

        storage_key = f"workspaces/{record.workspace_id}/exports/{record.id}/{zip_filename}"

        report_job_progress(
            db,
            job_id,
            progress_percent=88,
            stage="uploading",
            message=f"Uploading {zip_filename} to object storage...",
        )
        storage = get_object_storage()
        meta = storage.put_object(storage_key, zip_bytes, content_type="application/zip")
        presigned = storage.presign_download(meta.key)

        record.artifact_storage_key = meta.key
        record.artifact_digest = meta.sha256
        record.attachment_count = len(attachments) if record.include_attachments else 0
        record.status = ExportStatus.READY.value
        record.error_message = None
        record.completed_at = _utcnow()
        db.commit()

        return {
            "export_id": str(record.id),
            "recipe_name": record.recipe_name,
            "export_format": record.export_format,
            "filename": zip_filename,
            "data_filename": data_filename,
            "row_count": len(canonical_records),
            "include_attachments": record.include_attachments,
            "attachment_count": record.attachment_count,
            "artifact_digest": meta.sha256,
            "download_url": presigned.url,
            "completion_message": (
                f"Export '{record.recipe_name}' ready ({len(canonical_records)} rows, "
                f"{record.attachment_count} attachments, {zip_filename})"
            ),
        }
    except Exception as exc:
        record.status = ExportStatus.FAILED.value
        record.error_message = str(exc) or exc.__class__.__name__
        record.completed_at = _utcnow()
        db.commit()
        raise


def list_export_records(
    db: Session,
    *,
    workspace_id: UUID,
    user_id: UUID,
) -> list[ExportRecordResponse]:
    """List export records filtered by currently accessible dataset folders (A2/D4)."""
    visible_folders = get_accessible_folder_ids(db, workspace_id, user_id)
    if not visible_folders:
        return []
    rows = list(
        db.scalars(
            select(ExportRecord)
            .join(DatasetVersion, DatasetVersion.id == ExportRecord.dataset_version_id)
            .join(Dataset, Dataset.id == DatasetVersion.dataset_id)
            .where(
                ExportRecord.workspace_id == workspace_id,
                Dataset.folder_id.in_(visible_folders),
            )
            .order_by(ExportRecord.created_at.desc(), ExportRecord.id)
        ).all()
    )
    return _hydrate_export_responses(db, rows, include_download_url=True)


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
    return _hydrate_export_responses(db, [record], include_download_url=True)[0]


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

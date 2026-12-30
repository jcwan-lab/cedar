"""Asynchronous Project Export tasks: filtered Download (JSONL/CSV -> object storage) and Dataset Migration."""

import csv
from datetime import datetime, timezone
import io
import json
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from apps.api.core.errors import DatasetError, TemplateError
from apps.api.core.storage import get_object_storage
from apps.api.db.models.access import User
from apps.api.db.models.datasets import Dataset, ProjectExportTask
from apps.api.db.models.jobs import BackgroundJob
from apps.api.db.models.templates import Batch, Project
from apps.api.enums.datasets import DatasetErrorCode, ExportStatus, ProjectExportMode
from apps.api.enums.jobs import JobEventLevel
from apps.api.enums.templates import TemplateErrorCode
from apps.api.schemas.datasets import CreateProjectExportTaskRequest, ProjectExportTaskResponse
from apps.api.services.datasets.archive import (
    annotate_archive_paths,
    build_export_zip,
    collect_workspace_attachments,
)
from apps.api.services.datasets.folders import assert_folder_access
from apps.api.services.datasets.regression import regress_revisions
from apps.api.services.jobs import enqueue_job, report_job_progress, workspace_scope_key
from apps.api.services.workflow.management import get_project_details

PROJECT_EXPORT_DOWNLOAD_TASK = "projects.export.download"
PROJECT_EXPORT_MIGRATE_TASK = "projects.export.migrate"


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _assert_project(db: Session, workspace_id: UUID, project_id: UUID) -> Project:
    proj = db.scalar(select(Project).where(Project.id == project_id, Project.workspace_id == workspace_id))
    if proj is None:
        raise TemplateError(404, TemplateErrorCode.PROJECT_NOT_FOUND, "Project not found")
    return proj


def _hydrate_project_export_tasks(
    db: Session,
    tasks: list[ProjectExportTask],
) -> list[ProjectExportTaskResponse]:
    if not tasks:
        return []

    user_ids = {t.created_by for t in tasks if t.created_by is not None}
    user_map = (
        {u.id: u.username for u in db.scalars(select(User).where(User.id.in_(user_ids))).all()}
        if user_ids
        else {}
    )
    batch_ids = {t.batch_id for t in tasks if t.batch_id is not None}
    batch_map = (
        {b.id: b.name for b in db.scalars(select(Batch).where(Batch.id.in_(batch_ids))).all()}
        if batch_ids
        else {}
    )
    dataset_ids = {t.target_dataset_id for t in tasks if t.target_dataset_id is not None}
    dataset_map = (
        {d.id: d.name for d in db.scalars(select(Dataset).where(Dataset.id.in_(dataset_ids))).all()}
        if dataset_ids
        else {}
    )
    job_ids = {t.job_id for t in tasks if t.job_id is not None}
    job_progress_map = (
        {j.id: j.progress_percent for j in db.scalars(select(BackgroundJob).where(BackgroundJob.id.in_(job_ids))).all()}
        if job_ids
        else {}
    )

    storage = get_object_storage()
    results: list[ProjectExportTaskResponse] = []
    for t in tasks:
        download_url: str | None = None
        download_expires_at: datetime | None = None
        if (
            t.mode == ProjectExportMode.DOWNLOAD.value
            and t.status == ExportStatus.READY.value
            and t.artifact_storage_key
        ):
            presigned = storage.presign_download(t.artifact_storage_key)
            download_url = presigned.url
            download_expires_at = presigned.expires_at

        progress = (
            job_progress_map.get(t.job_id)
            if t.job_id and t.job_id in job_progress_map
            else (100 if t.status == ExportStatus.READY.value else 0)
        )
        results.append(
            ProjectExportTaskResponse(
                display_id=t.display_id,
                id=t.id,
                workspace_id=t.workspace_id,
                project_id=t.project_id,
                mode=ProjectExportMode(t.mode),
                status=ExportStatus(t.status),
                batch_id=t.batch_id,
                batch_name=batch_map.get(t.batch_id) if t.batch_id else None,
                status_filter=t.status_filter,
                search_query=t.search_query,
                export_format=t.export_format,
                include_attachments=bool(t.include_attachments),
                attachment_count=int(t.attachment_count or 0),
                target_dataset_id=t.target_dataset_id,
                target_dataset_name=dataset_map.get(t.target_dataset_id) if t.target_dataset_id else None,
                filename=t.filename,
                row_count=t.row_count,
                artifact_digest=t.artifact_digest,
                download_url=download_url,
                download_expires_at=download_expires_at,
                error_message=t.error_message,
                job_id=t.job_id,
                progress_percent=progress or 0,
                created_by=t.created_by,
                created_by_username=user_map.get(t.created_by) if t.created_by else None,
                created_at=t.created_at,
                completed_at=t.completed_at,
            )
        )
    return results


def create_project_export_task(
    db: Session,
    *,
    workspace_id: UUID,
    project_id: UUID,
    user_id: UUID,
    req: CreateProjectExportTaskRequest,
) -> ProjectExportTaskResponse:
    """Create an asynchronous Project Export task (Download file or Migrate to Dataset)."""
    proj = _assert_project(db, workspace_id, project_id)

    target_ds: Dataset | None = None
    if req.mode == ProjectExportMode.MIGRATE:
        if req.target_dataset_id is None:
            raise DatasetError(422, DatasetErrorCode.DATASET_NOT_FOUND, "Target dataset is required for migrate mode")
        target_ds = db.scalar(
            select(Dataset).where(Dataset.id == req.target_dataset_id, Dataset.workspace_id == workspace_id)
        )
        if target_ds is None:
            raise DatasetError(404, DatasetErrorCode.DATASET_NOT_FOUND, "Target dataset not found")
        assert_folder_access(db, workspace_id, user_id, target_ds.folder_id)

    slug = proj.name.lower().replace(" ", "-")
    planned_filename = (
        f"{slug}-{req.status}.zip" if req.mode == ProjectExportMode.DOWNLOAD else None
    )

    task = ProjectExportTask(
        workspace_id=workspace_id,
        project_id=project_id,
        created_by=user_id,
        mode=req.mode.value,
        status=ExportStatus.PENDING.value,
        batch_id=req.batch_id,
        status_filter=req.status,
        search_query=req.search.strip() if req.search and req.search.strip() else None,
        export_format=req.format if req.mode == ProjectExportMode.DOWNLOAD else None,
        include_attachments=req.include_attachments if req.mode == ProjectExportMode.DOWNLOAD else False,
        attachment_count=0,
        target_dataset_id=target_ds.id if target_ds else None,
        filename=planned_filename,
        row_count=0,
    )
    db.add(task)
    db.flush()

    if req.mode == ProjectExportMode.DOWNLOAD:
        task_name = PROJECT_EXPORT_DOWNLOAD_TASK
        att_label = "+attachments" if req.include_attachments else "metadata-only"
        title = f"Project Export ({req.format.upper()} ZIP, {att_label}): {proj.name}"
    else:
        task_name = PROJECT_EXPORT_MIGRATE_TASK
        title = f"Migrate to Dataset ({target_ds.name if target_ds else ''}): {proj.name}"

    job, _ = enqueue_job(
        db,
        scope_key=workspace_scope_key(workspace_id),
        task_name=task_name,
        idempotency_key=f"project-export:{task.id}",
        subject_type="project_export_task",
        subject_id=str(task.id),
        actor_user_id=user_id,
        title=title,
        payload={
            "workspace_id": str(workspace_id),
            "project_id": str(project_id),
            "project_name": proj.name,
            "export_task_id": str(task.id),
            "mode": req.mode.value,
            "user_id": str(user_id),
        },
        max_attempts=2,
        commit=False,
    )
    task.job_id = job.id
    db.commit()
    return _hydrate_project_export_tasks(db, [task])[0]


def list_project_export_tasks(
    db: Session,
    *,
    workspace_id: UUID,
    project_id: UUID,
) -> list[ProjectExportTaskResponse]:
    _assert_project(db, workspace_id, project_id)
    rows = list(
        db.scalars(
            select(ProjectExportTask)
            .where(
                ProjectExportTask.workspace_id == workspace_id,
                ProjectExportTask.project_id == project_id,
            )
            .order_by(ProjectExportTask.created_at.desc())
        ).all()
    )
    return _hydrate_project_export_tasks(db, rows)


def get_project_export_task(
    db: Session,
    *,
    workspace_id: UUID,
    project_id: UUID,
    export_id: UUID,
) -> ProjectExportTaskResponse:
    _assert_project(db, workspace_id, project_id)
    task = db.scalar(
        select(ProjectExportTask).where(
            ProjectExportTask.id == export_id,
            ProjectExportTask.workspace_id == workspace_id,
            ProjectExportTask.project_id == project_id,
        )
    )
    if task is None:
        raise DatasetError(404, DatasetErrorCode.EXPORT_NOT_FOUND, "Project export task not found")
    return _hydrate_project_export_tasks(db, [task])[0]


def execute_project_export_download_job(
    db: Session,
    job_id: UUID,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """Execute async project export download task: filter -> serialize -> store in object storage."""
    export_task_id = UUID(str(payload["export_task_id"]))
    task = db.get(ProjectExportTask, export_task_id)
    if task is None:
        raise DatasetError(404, DatasetErrorCode.EXPORT_NOT_FOUND, "Project export task not found")

    task.status = ExportStatus.RUNNING.value
    task.error_message = None
    db.commit()

    try:
        proj = _assert_project(db, task.workspace_id, task.project_id)
        report_job_progress(
            db,
            job_id,
            progress_percent=15,
            stage="filtering",
            message=f"Filtering items in project '{proj.name}' (status={task.status_filter})...",
        )
        details = get_project_details(
            db,
            workspace_id=task.workspace_id,
            project_id=task.project_id,
            search=task.search_query,
            batch_id=task.batch_id,
            status=task.status_filter,
        )
        records = [
            {
                "source_item_id": str(item.source_item_id),
                "stable_sample_key": item.stable_sample_key,
                "batch_name": item.batch_name,
                "status": item.current_status,
                "accepted_revision_id": str(item.accepted_revision_id) if item.accepted_revision_id else None,
                "input": item.input_payload,
                "annotation": item.latest_payload,
            }
            for item in details.items
        ]

        attachments = []
        path_by_key: dict[str, str] = {}
        if task.include_attachments:
            report_job_progress(
                db,
                job_id,
                progress_percent=35,
                stage="attachments",
                message="Collecting referenced media attachments (audio, etc.)...",
            )
            attachments, missing_keys, path_by_key = collect_workspace_attachments(
                workspace_id=task.workspace_id,
                payloads=[{"input": r["input"], "annotation": r["annotation"]} for r in records],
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
                records = [annotate_archive_paths(r, path_by_key) for r in records]

        fmt = task.export_format or "jsonl"
        slug = proj.name.lower().replace(" ", "-")
        data_filename = f"{slug}-{task.status_filter}.{fmt}"
        zip_filename = task.filename or f"{slug}-{task.status_filter}.zip"
        if not zip_filename.endswith(".zip"):
            zip_filename = f"{slug}-{task.status_filter}.zip"

        report_job_progress(
            db,
            job_id,
            progress_percent=55,
            stage="serializing",
            message=f"Serializing {len(records)} item(s) to {fmt.upper()}...",
            details={
                "row_count": len(records),
                "format": fmt,
                "include_attachments": task.include_attachments,
                "attachment_count": len(attachments),
            },
        )

        if fmt == "csv":
            buf = io.StringIO()
            writer = csv.writer(buf)
            writer.writerow(
                ["stable_sample_key", "batch_name", "status", "accepted_revision_id", "input_json", "annotation_json"]
            )
            for rec in records:
                writer.writerow(
                    [
                        rec["stable_sample_key"],
                        rec["batch_name"],
                        rec["status"],
                        rec["accepted_revision_id"] or "",
                        json.dumps(rec["input"], ensure_ascii=False),
                        json.dumps(rec["annotation"], ensure_ascii=False),
                    ]
                )
            data_bytes = buf.getvalue().encode("utf-8")
        else:
            jsonl = "\n".join(json.dumps(rec, ensure_ascii=False) for rec in records)
            data_bytes = jsonl.encode("utf-8")

        report_job_progress(
            db,
            job_id,
            progress_percent=75,
            stage="packaging",
            message=(
                f"Packaging {data_filename} + {len(attachments)} attachment(s) into {zip_filename}..."
                if task.include_attachments
                else f"Packaging {data_filename} into {zip_filename} (without attachments)..."
            ),
        )
        zip_bytes = build_export_zip(
            data_filename=data_filename,
            data_bytes=data_bytes,
            attachments=attachments if task.include_attachments else [],
        )

        report_job_progress(
            db,
            job_id,
            progress_percent=88,
            stage="uploading",
            message=f"Uploading {zip_filename} to object storage...",
        )
        storage = get_object_storage()
        storage_key = f"workspaces/{task.workspace_id}/project-exports/{task.id}/{zip_filename}"
        meta = storage.put_object(storage_key, zip_bytes, content_type="application/zip")
        presigned = storage.presign_download(meta.key)

        task.filename = zip_filename
        task.row_count = len(records)
        task.attachment_count = len(attachments) if task.include_attachments else 0
        task.artifact_storage_key = meta.key
        task.artifact_digest = meta.sha256
        task.status = ExportStatus.READY.value
        task.error_message = None
        task.completed_at = _utcnow()
        db.commit()

        return {
            "export_task_id": str(task.id),
            "project_id": str(task.project_id),
            "mode": ProjectExportMode.DOWNLOAD.value,
            "filename": zip_filename,
            "data_filename": data_filename,
            "row_count": len(records),
            "include_attachments": task.include_attachments,
            "attachment_count": task.attachment_count,
            "artifact_digest": meta.sha256,
            "download_url": presigned.url,
            "completion_message": (
                f"Export ready: {zip_filename} ({len(records)} rows, {task.attachment_count} attachments)"
            ),
        }
    except Exception as exc:
        task.status = ExportStatus.FAILED.value
        task.error_message = str(exc) or exc.__class__.__name__
        task.completed_at = _utcnow()
        db.commit()
        raise


def execute_project_export_migrate_job(
    db: Session,
    job_id: UUID,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """Execute async project migrate task: filter accepted revisions -> regress into target dataset."""
    export_task_id = UUID(str(payload["export_task_id"]))
    task = db.get(ProjectExportTask, export_task_id)
    if task is None:
        raise DatasetError(404, DatasetErrorCode.EXPORT_NOT_FOUND, "Project export task not found")

    task.status = ExportStatus.RUNNING.value
    task.error_message = None
    db.commit()

    try:
        proj = _assert_project(db, task.workspace_id, task.project_id)
        if task.target_dataset_id is None:
            raise DatasetError(422, DatasetErrorCode.DATASET_NOT_FOUND, "Target dataset is missing")
        target_ds = db.get(Dataset, task.target_dataset_id)
        if target_ds is None:
            raise DatasetError(404, DatasetErrorCode.DATASET_NOT_FOUND, "Target dataset not found")

        report_job_progress(
            db,
            job_id,
            progress_percent=20,
            stage="filtering",
            message=f"Collecting accepted revisions in project '{proj.name}'...",
        )
        details = get_project_details(
            db,
            workspace_id=task.workspace_id,
            project_id=task.project_id,
            search=task.search_query,
            batch_id=task.batch_id,
            status=task.status_filter,
        )
        rev_ids = [item.accepted_revision_id for item in details.items if item.accepted_revision_id is not None]
        if not rev_ids:
            raise DatasetError(
                422,
                DatasetErrorCode.NOT_ACCEPTED,
                "No accepted revisions match the selected filter criteria for migration",
            )

        report_job_progress(
            db,
            job_id,
            progress_percent=60,
            stage="migrating",
            message=f"Migrating {len(rev_ids)} accepted revision(s) into dataset '{target_ds.name}'...",
            details={"row_count": len(rev_ids), "target_dataset_id": str(target_ds.id)},
        )
        actor_id = task.created_by or UUID(str(payload["user_id"]))
        regress_revisions(
            db,
            workspace_id=task.workspace_id,
            user_id=actor_id,
            dataset_id=target_ds.id,
            accepted_revision_ids=rev_ids,
        )

        task.row_count = len(rev_ids)
        task.status = ExportStatus.READY.value
        task.error_message = None
        task.completed_at = _utcnow()
        db.commit()

        return {
            "export_task_id": str(task.id),
            "project_id": str(task.project_id),
            "mode": ProjectExportMode.MIGRATE.value,
            "row_count": len(rev_ids),
            "target_dataset_id": str(target_ds.id),
            "target_dataset_name": target_ds.name,
            "completion_message": f"Migrated {len(rev_ids)} accepted revision(s) to dataset '{target_ds.name}'",
        }
    except Exception as exc:
        task.status = ExportStatus.FAILED.value
        task.error_message = str(exc) or exc.__class__.__name__
        task.completed_at = _utcnow()
        db.commit()
        raise

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, status
from sqlalchemy.orm import Session

from apps.api.core.deps import get_current_auth
from apps.api.db.session import get_db
from apps.api.enums.access import ModuleKey
from apps.api.schemas.datasets import (
    CreateExportRequest,
    ExportRecordResponse,
    ImportPreannotationsRequest,
    ImportedPreannotationItemResponse,
)
from apps.api.services.access import AuthenticatedContext, assert_workspace_module_access
from apps.api.services.datasets import (
    create_training_export,
    get_export_record,
    import_mapped_preannotations_to_batch,
    list_export_records,
)
from apps.api.workers.async_tasks.runner import schedule_job_execution

router = APIRouter(prefix="/workspaces/{workspace_id}", tags=["exports"])


@router.get("/exports", response_model=list[ExportRecordResponse])
def get_exports_list(
    workspace_id: UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[ExportRecordResponse]:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.DATASETS)
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.EXPORTS)
    return list_export_records(db, workspace_id=workspace_id, user_id=auth.user.id)


@router.post("/exports", response_model=ExportRecordResponse, status_code=status.HTTP_201_CREATED)
def post_create_export(
    workspace_id: UUID,
    payload: CreateExportRequest,
    background_tasks: BackgroundTasks,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> ExportRecordResponse:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.DATASETS)
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.EXPORTS)
    record = create_training_export(
        db,
        workspace_id=workspace_id,
        user_id=auth.user.id,
        dataset_version_id=payload.dataset_version_id,
        recipe_name=payload.recipe_name,
        export_format=payload.export_format,
        include_attachments=payload.include_attachments,
        field_mapping=payload.field_mapping,
        transforms=payload.transforms,
        notes=payload.notes,
    )
    if record.job_id is not None:
        schedule_job_execution(background_tasks, record.job_id)
    return record


@router.get("/exports/{export_id}", response_model=ExportRecordResponse)
def get_export_detail(
    workspace_id: UUID,
    export_id: UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> ExportRecordResponse:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.DATASETS)
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.EXPORTS)
    return get_export_record(db, workspace_id=workspace_id, user_id=auth.user.id, export_id=export_id)


@router.post(
    "/batches/{batch_id}/import-preannotations",
    response_model=list[ImportedPreannotationItemResponse],
    status_code=status.HTTP_201_CREATED,
)
def post_import_preannotations(
    workspace_id: UUID,
    batch_id: UUID,
    payload: ImportPreannotationsRequest,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[ImportedPreannotationItemResponse]:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.PROJECTS)
    return import_mapped_preannotations_to_batch(
        db,
        workspace_id=workspace_id,
        batch_id=batch_id,
        actor_user_id=auth.user.id,
        file_format=payload.file_format,
        content=payload.content,
        sample_key_field=payload.sample_key_field,
        input_mapping=payload.input_mapping,
        annotation_mapping=payload.annotation_mapping,
        media_assets=payload.media_assets,
        preview_only=payload.preview_only,
    )

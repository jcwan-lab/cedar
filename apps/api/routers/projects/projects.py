from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, status
from sqlalchemy.orm import Session

from apps.api.core.deps import get_current_auth
from apps.api.db.session import get_db
from apps.api.enums.access import ModuleKey
from apps.api.schemas.datasets import CreateProjectExportTaskRequest, ProjectExportTaskResponse
from apps.api.schemas.templates import (
    BatchResponse,
    CreateWorkflowBatchRequest,
    CreateProjectRequest,
    ProjectResponse,
    UpdateProjectRequest,
)
from apps.api.schemas.workflow import (
    ProjectDetailsResponse,
    ProjectMetricsResponse,
    ProjectOverviewResponse,
)
from apps.api.services.access import AuthenticatedContext, assert_workspace_module_access
from apps.api.services.templates import (
    create_batch,
    create_project,
    list_project_batches,
    list_projects,
    update_project,
)
from apps.api.services.workflow.management import (
    get_project_details,
    get_project_metrics,
    get_project_overview,
)
from apps.api.services.workflow.project_exports import (
    create_project_export_task,
    get_project_export_task,
    list_project_export_tasks,
)
from apps.api.workers.async_tasks.runner import schedule_job_execution

router = APIRouter(prefix="/workspaces/{workspace_id}/projects", tags=["projects"])


@router.get("", response_model=list[ProjectResponse])
def get_workspace_projects(
    workspace_id: UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[ProjectResponse]:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.PROJECTS)
    return list_projects(db, workspace_id)


@router.post("", response_model=ProjectResponse, status_code=status.HTTP_201_CREATED)
def post_create_project(
    workspace_id: UUID,
    payload: CreateProjectRequest,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> ProjectResponse:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.PROJECTS)
    return create_project(
        db=db,
        workspace_id=workspace_id,
        actor_user_id=auth.user.id,
        name=payload.name,
        description=payload.description,
    )


@router.patch("/{project_id}", response_model=ProjectResponse)
def patch_update_project(
    workspace_id: UUID,
    project_id: UUID,
    payload: UpdateProjectRequest,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> ProjectResponse:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.PROJECTS)
    return update_project(
        db=db,
        workspace_id=workspace_id,
        project_id=project_id,
        name=payload.name,
        description=payload.description,
    )


@router.get("/{project_id}/batches", response_model=list[BatchResponse])
def get_project_batches(
    workspace_id: UUID,
    project_id: UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[BatchResponse]:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.PROJECTS)
    return list_project_batches(db, workspace_id, project_id)


@router.post("/{project_id}/batches", response_model=BatchResponse, status_code=status.HTTP_201_CREATED)
def post_create_batch(
    workspace_id: UUID,
    project_id: UUID,
    payload: CreateWorkflowBatchRequest,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> BatchResponse:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.PROJECTS)
    return create_batch(
        db=db,
        workspace_id=workspace_id,
        actor_user_id=auth.user.id,
        project_id=project_id,
        name=payload.name,
        template_version_id=payload.template_version_id,
        steps=payload.steps,
    )


@router.get("/{project_id}/overview", response_model=ProjectOverviewResponse)
def get_project_overview_route(
    workspace_id: UUID,
    project_id: UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> ProjectOverviewResponse:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.PROJECTS)
    return get_project_overview(db, workspace_id=workspace_id, project_id=project_id)


@router.get("/{project_id}/details", response_model=ProjectDetailsResponse)
def get_project_details_route(
    workspace_id: UUID,
    project_id: UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
    search: str | None = None,
    batch_id: UUID | None = None,
    step_id: UUID | None = None,
    status: str | None = None,
    user_id: UUID | None = None,
) -> ProjectDetailsResponse:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.PROJECTS)
    return get_project_details(
        db,
        workspace_id=workspace_id,
        project_id=project_id,
        search=search,
        batch_id=batch_id,
        step_id=step_id,
        status=status,
        user_id=user_id,
    )


@router.get("/{project_id}/metrics", response_model=ProjectMetricsResponse)
def get_project_metrics_route(
    workspace_id: UUID,
    project_id: UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
    search: str | None = None,
    batch_id: UUID | None = None,
    step_id: UUID | None = None,
    user_id: UUID | None = None,
) -> ProjectMetricsResponse:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.PROJECTS)
    return get_project_metrics(
        db,
        workspace_id=workspace_id,
        project_id=project_id,
        search=search,
        batch_id=batch_id,
        step_id=step_id,
        user_id=user_id,
    )


@router.post("/{project_id}/export", response_model=ProjectExportTaskResponse, status_code=status.HTTP_201_CREATED)
def post_project_export_route(
    workspace_id: UUID,
    project_id: UUID,
    payload: CreateProjectExportTaskRequest,
    background_tasks: BackgroundTasks,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> ProjectExportTaskResponse:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.PROJECTS)
    task = create_project_export_task(
        db,
        workspace_id=workspace_id,
        project_id=project_id,
        user_id=auth.user.id,
        req=payload,
    )
    if task.job_id is not None:
        schedule_job_execution(background_tasks, task.job_id)
    return task


@router.get("/{project_id}/exports", response_model=list[ProjectExportTaskResponse])
def get_project_exports_route(
    workspace_id: UUID,
    project_id: UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[ProjectExportTaskResponse]:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.PROJECTS)
    return list_project_export_tasks(db, workspace_id=workspace_id, project_id=project_id)


@router.get("/{project_id}/exports/{export_id}", response_model=ProjectExportTaskResponse)
def get_project_export_detail_route(
    workspace_id: UUID,
    project_id: UUID,
    export_id: UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> ProjectExportTaskResponse:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.PROJECTS)
    return get_project_export_task(db, workspace_id=workspace_id, project_id=project_id, export_id=export_id)

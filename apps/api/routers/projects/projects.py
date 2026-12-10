from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from apps.api.core.deps import get_current_auth
from apps.api.db.session import get_db
from apps.api.enums.access import ModuleKey
from apps.api.schemas.templates import (
    BatchResponse,
    CreateBatchRequest,
    CreateProjectRequest,
    ProjectResponse,
)
from apps.api.services.access import AuthenticatedContext, assert_workspace_module_access
from apps.api.services.templates import (
    create_batch,
    create_project,
    list_project_batches,
    list_projects,
)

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
    payload: CreateBatchRequest,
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
    )

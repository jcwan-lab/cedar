from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from apps.api.core.deps import get_current_auth
from apps.api.db.session import get_db
from apps.api.enums.access import ModuleKey
from apps.api.schemas.workflow import (
    BindProjectGroupRoleRequest,
    BindProjectMemberRoleRequest,
    ProjectRolesResponse,
)
from apps.api.services.access import AuthenticatedContext, assert_workspace_module_access
from apps.api.services.groups import (
    bind_project_group_role,
    bind_project_member_role,
    get_project_roles,
)

router = APIRouter(prefix="/workspaces/{workspace_id}/projects/{project_id}/roles", tags=["projects"])


@router.get("", response_model=ProjectRolesResponse)
def get_roles(
    workspace_id: UUID,
    project_id: UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> ProjectRolesResponse:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.PROJECTS)
    return get_project_roles(db, workspace_id, project_id)


@router.post("/members", response_model=ProjectRolesResponse)
def post_bind_member_role(
    workspace_id: UUID,
    project_id: UUID,
    payload: BindProjectMemberRoleRequest,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> ProjectRolesResponse:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.PROJECTS)
    return bind_project_member_role(db, workspace_id, project_id, payload.user_id, payload.role)


@router.post("/groups", response_model=ProjectRolesResponse)
def post_bind_group_role(
    workspace_id: UUID,
    project_id: UUID,
    payload: BindProjectGroupRoleRequest,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> ProjectRolesResponse:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.PROJECTS)
    return bind_project_group_role(db, workspace_id, project_id, payload.group_id, payload.role)

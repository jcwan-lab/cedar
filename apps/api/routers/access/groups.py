from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from apps.api.core.deps import get_current_auth
from apps.api.db.session import get_db
from apps.api.schemas.workflow import (
    CreateWorkspaceGroupRequest,
    RenameWorkspaceGroupRequest,
    WorkspaceGroupMemberActionRequest,
    WorkspaceGroupResponse,
)
from apps.api.services.access import AuthenticatedContext, assert_workspace_admin, assert_workspace_member
from apps.api.services.groups import (
    add_group_member,
    create_workspace_group,
    list_workspace_groups,
    remove_group_member,
    rename_workspace_group,
)

router = APIRouter(prefix="/workspaces/{workspace_id}/groups", tags=["workspaces"])


@router.get("", response_model=list[WorkspaceGroupResponse])
def get_groups(
    workspace_id: UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[WorkspaceGroupResponse]:
    assert_workspace_member(db, auth.user.id, workspace_id)
    return list_workspace_groups(db, workspace_id)


@router.post("", response_model=WorkspaceGroupResponse, status_code=status.HTTP_201_CREATED)
def post_create_group(
    workspace_id: UUID,
    payload: CreateWorkspaceGroupRequest,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> WorkspaceGroupResponse:
    assert_workspace_admin(db, auth.user.id, workspace_id)
    return create_workspace_group(db, workspace_id, payload.name)


@router.patch("/{group_id}", response_model=WorkspaceGroupResponse)
def patch_rename_group(
    workspace_id: UUID,
    group_id: UUID,
    payload: RenameWorkspaceGroupRequest,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> WorkspaceGroupResponse:
    assert_workspace_admin(db, auth.user.id, workspace_id)
    return rename_workspace_group(db, workspace_id, group_id, payload.name)


@router.post("/{group_id}/members", response_model=WorkspaceGroupResponse)
def post_add_group_member(
    workspace_id: UUID,
    group_id: UUID,
    payload: WorkspaceGroupMemberActionRequest,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> WorkspaceGroupResponse:
    assert_workspace_admin(db, auth.user.id, workspace_id)
    return add_group_member(db, workspace_id, group_id, payload.user_id)


@router.delete("/{group_id}/members/{user_id}", response_model=WorkspaceGroupResponse)
def delete_group_member(
    workspace_id: UUID,
    group_id: UUID,
    user_id: UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> WorkspaceGroupResponse:
    assert_workspace_admin(db, auth.user.id, workspace_id)
    return remove_group_member(db, workspace_id, group_id, user_id)

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.orm import Session

from apps.api.core.deps import get_current_auth
from apps.api.db.session import get_db
from apps.api.enums.access import ModuleKey
from apps.api.schemas.access import (
    ModuleAccessProbeResponse,
    SetWorkspaceModulesRequest,
    UpsertWorkspaceMemberRequest,
    WorkspaceMemberResponse,
)
from apps.api.services.access import (
    AuthenticatedContext,
    assert_workspace_admin,
    assert_workspace_module_access,
    list_workspace_members,
    remove_workspace_member,
    set_workspace_member_modules,
    upsert_workspace_member,
)

router = APIRouter(prefix="/workspaces", tags=["workspaces"])


@router.get("/{workspace_id}/members", response_model=list[WorkspaceMemberResponse])
def get_workspace_members(
    workspace_id: UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[WorkspaceMemberResponse]:
    if not auth.user.is_platform_admin:
        assert_workspace_admin(db, auth.user.id, workspace_id)
    return list_workspace_members(db, workspace_id)


@router.put("/{workspace_id}/members", response_model=WorkspaceMemberResponse)
def put_workspace_member(
    workspace_id: UUID,
    payload: UpsertWorkspaceMemberRequest,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> WorkspaceMemberResponse:
    if not auth.user.is_platform_admin:
        assert_workspace_admin(db, auth.user.id, workspace_id)
    return upsert_workspace_member(
        db=db,
        actor_user_id=auth.user.id,
        workspace_id=workspace_id,
        target_user_id=payload.user_id,
        is_workspace_admin=payload.is_workspace_admin,
    )


@router.delete("/{workspace_id}/members/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_workspace_member_route(
    workspace_id: UUID,
    user_id: UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    if not auth.user.is_platform_admin:
        assert_workspace_admin(db, auth.user.id, workspace_id)
    remove_workspace_member(db=db, actor_user_id=auth.user.id, workspace_id=workspace_id, target_user_id=user_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.put("/{workspace_id}/members/{user_id}/modules", response_model=WorkspaceMemberResponse)
def put_workspace_member_modules(
    workspace_id: UUID,
    user_id: UUID,
    payload: SetWorkspaceModulesRequest,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> WorkspaceMemberResponse:
    assert_workspace_admin(db, auth.user.id, workspace_id)
    return set_workspace_member_modules(
        db=db,
        actor_user_id=auth.user.id,
        workspace_id=workspace_id,
        target_user_id=user_id,
        modules=payload.modules,
    )


@router.get("/{workspace_id}/modules/{module_key}/access", response_model=ModuleAccessProbeResponse)
def get_module_access_probe(
    workspace_id: UUID,
    module_key: ModuleKey,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> ModuleAccessProbeResponse:
    assert_workspace_module_access(db, auth.user.id, workspace_id, module_key)
    return ModuleAccessProbeResponse(workspace_id=workspace_id, module=module_key)

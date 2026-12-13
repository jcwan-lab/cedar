from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from apps.api.core.deps import get_current_auth
from apps.api.db.session import get_db
from apps.api.enums.access import ModuleKey
from apps.api.schemas.datasets import (
    CreateFolderRequest,
    DatasetFolderResponse,
    GrantFolderMemberRequest,
    MoveFolderRequest,
    UpdateFolderRequest,
)
from apps.api.services.access import (
    AuthenticatedContext,
    assert_workspace_admin,
    assert_workspace_module_access,
)
from apps.api.services.datasets import (
    create_folder,
    grant_folder_member,
    list_accessible_folders,
    move_folder,
    revoke_folder_member,
    update_folder,
)

router = APIRouter(prefix="/workspaces/{workspace_id}/dataset-folders", tags=["datasets"])


@router.get("", response_model=list[DatasetFolderResponse])
def get_folders(
    workspace_id: UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[DatasetFolderResponse]:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.DATASETS)
    return list_accessible_folders(db, workspace_id, auth.user.id)


@router.post("", response_model=DatasetFolderResponse, status_code=status.HTTP_201_CREATED)
def post_create_folder(
    workspace_id: UUID,
    payload: CreateFolderRequest,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> DatasetFolderResponse:
    assert_workspace_admin(db, auth.user.id, workspace_id)
    return create_folder(
        db,
        workspace_id,
        payload.name,
        payload.parent_id,
        description=payload.description,
        template_id=payload.template_id,
    )


@router.patch("/{folder_id}", response_model=DatasetFolderResponse)
def patch_update_folder(
    workspace_id: UUID,
    folder_id: UUID,
    payload: UpdateFolderRequest,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> DatasetFolderResponse:
    assert_workspace_admin(db, auth.user.id, workspace_id)
    return update_folder(
        db,
        workspace_id=workspace_id,
        folder_id=folder_id,
        name=payload.name,
        description=payload.description,
        template_id=payload.template_id,
        clear_template=payload.clear_template,
    )


@router.post("/{folder_id}/move", response_model=DatasetFolderResponse)
def post_move_folder(
    workspace_id: UUID,
    folder_id: UUID,
    payload: MoveFolderRequest,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> DatasetFolderResponse:
    assert_workspace_admin(db, auth.user.id, workspace_id)
    return move_folder(db, workspace_id=workspace_id, folder_id=folder_id, new_parent_id=payload.new_parent_id)


@router.post("/{folder_id}/members", response_model=DatasetFolderResponse)
def post_grant_folder_member(
    workspace_id: UUID,
    folder_id: UUID,
    payload: GrantFolderMemberRequest,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> DatasetFolderResponse:
    assert_workspace_admin(db, auth.user.id, workspace_id)
    return grant_folder_member(
        db,
        workspace_id=workspace_id,
        folder_id=folder_id,
        target_user_id=payload.user_id,
        actor_user_id=auth.user.id,
    )


@router.delete("/{folder_id}/members/{user_id}", response_model=DatasetFolderResponse)
def delete_folder_member(
    workspace_id: UUID,
    folder_id: UUID,
    user_id: UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> DatasetFolderResponse:
    assert_workspace_admin(db, auth.user.id, workspace_id)
    return revoke_folder_member(db, workspace_id=workspace_id, folder_id=folder_id, target_user_id=user_id)

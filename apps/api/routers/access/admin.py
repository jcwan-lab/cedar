from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from apps.api.core.deps import require_platform_admin
from apps.api.db.session import get_db
from apps.api.schemas.access import (
    CreateUserRequest,
    CreateWorkspaceRequest,
    InviteUserRequest,
    IssueResetTokenRequest,
    OneTimeTokenResponse,
    ResetPasswordRequest,
    UserProfile,
    WorkspaceResponse,
)
from apps.api.services.access import (
    AuthenticatedContext,
    activate_user,
    create_user,
    create_workspace,
    deactivate_user,
    invite_user,
    issue_password_reset_token,
    list_users,
    list_workspaces,
    reset_user_password,
)

router = APIRouter(prefix="/admin", tags=["admin"])


@router.get("/users", response_model=list[UserProfile])
def get_users(
    auth: Annotated[AuthenticatedContext, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> list[UserProfile]:
    _ = auth
    return list_users(db)


@router.post("/users", response_model=UserProfile, status_code=status.HTTP_201_CREATED)
def post_create_user(
    payload: CreateUserRequest,
    auth: Annotated[AuthenticatedContext, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> UserProfile:
    return create_user(
        db=db,
        actor_user_id=auth.user.id,
        username=payload.username,
        password=payload.password,
        is_platform_admin=payload.is_platform_admin,
    )


@router.post("/users/invite", response_model=OneTimeTokenResponse, status_code=status.HTTP_201_CREATED)
def post_invite_user(
    payload: InviteUserRequest,
    auth: Annotated[AuthenticatedContext, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> OneTimeTokenResponse:
    return invite_user(
        db=db,
        actor_user_id=auth.user.id,
        username=payload.username,
        is_platform_admin=payload.is_platform_admin,
        ttl_minutes=payload.ttl_minutes,
    )


@router.post("/users/{user_id}/reset-token", response_model=OneTimeTokenResponse, status_code=status.HTTP_201_CREATED)
def post_issue_reset_token(
    user_id: UUID,
    auth: Annotated[AuthenticatedContext, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
    payload: IssueResetTokenRequest | None = None,
) -> OneTimeTokenResponse:
    ttl_minutes = payload.ttl_minutes if payload is not None else 60
    return issue_password_reset_token(
        db=db,
        actor_user_id=auth.user.id,
        target_user_id=user_id,
        ttl_minutes=ttl_minutes,
    )


@router.post("/users/{user_id}/deactivate", response_model=UserProfile)
def post_deactivate_user(
    user_id: UUID,
    auth: Annotated[AuthenticatedContext, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> UserProfile:
    return deactivate_user(db=db, actor_user_id=auth.user.id, target_user_id=user_id)


@router.post("/users/{user_id}/activate", response_model=UserProfile)
def post_activate_user(
    user_id: UUID,
    auth: Annotated[AuthenticatedContext, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> UserProfile:
    return activate_user(db=db, actor_user_id=auth.user.id, target_user_id=user_id)


@router.post("/users/{user_id}/reset-password", response_model=UserProfile)
def post_reset_password(
    user_id: UUID,
    payload: ResetPasswordRequest,
    auth: Annotated[AuthenticatedContext, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> UserProfile:
    return reset_user_password(
        db=db,
        actor_user_id=auth.user.id,
        target_user_id=user_id,
        new_password=payload.password,
    )


@router.get("/workspaces", response_model=list[WorkspaceResponse])
def get_workspaces(
    auth: Annotated[AuthenticatedContext, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> list[WorkspaceResponse]:
    _ = auth
    return list_workspaces(db)


@router.post("/workspaces", response_model=WorkspaceResponse, status_code=status.HTTP_201_CREATED)
def post_create_workspace(
    payload: CreateWorkspaceRequest,
    auth: Annotated[AuthenticatedContext, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> WorkspaceResponse:
    return create_workspace(db=db, actor_user_id=auth.user.id, slug=payload.slug, name=payload.name)

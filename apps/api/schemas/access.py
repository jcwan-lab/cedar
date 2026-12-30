from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import Field

from apps.api.db.serialization import CedarInputSchema, CedarSchema, DisplayId
from apps.api.enums.access import ClientType, ModuleKey, OneTimeTokenPurpose


class LoginRequest(CedarInputSchema):
    username: str = Field(min_length=1, max_length=128)
    password: str = Field(min_length=1, max_length=256)
    client_type: ClientType = ClientType.WEB


class WorkspaceSummary(CedarSchema):
    display_id: DisplayId
    id: UUID
    slug: str
    name: str
    is_workspace_admin: bool
    modules: list[ModuleKey]


class UserProfile(CedarSchema):
    display_id: DisplayId
    id: UUID
    username: str
    is_active: bool
    is_platform_admin: bool


class AuthSessionResponse(CedarSchema):
    navigator_enabled: bool = False
    oauth_grants_url: str | None = None
    user: UserProfile
    client_type: ClientType
    active_workspace_id: UUID | None
    workspaces: list[WorkspaceSummary]
    access_token: str | None = None
    csrf_token: str | None = None
    expires_at: datetime


class SwitchWorkspaceRequest(CedarInputSchema):
    workspace_id: UUID


class CreateUserRequest(CedarInputSchema):
    username: str = Field(min_length=2, max_length=128)
    password: str = Field(min_length=8, max_length=256)
    is_platform_admin: bool = False


class ResetPasswordRequest(CedarInputSchema):
    password: str = Field(min_length=8, max_length=256)


class InviteUserRequest(CedarInputSchema):
    username: str = Field(min_length=2, max_length=128)
    is_platform_admin: bool = False
    ttl_minutes: int = Field(default=1440, ge=5, le=10080)


class IssueResetTokenRequest(CedarInputSchema):
    ttl_minutes: int = Field(default=60, ge=5, le=1440)


class OneTimeTokenResponse(CedarSchema):
    user: UserProfile
    purpose: OneTimeTokenPurpose
    token: str
    expires_at: datetime


class RedeemTokenRequest(CedarInputSchema):
    token: str = Field(min_length=16, max_length=256)
    new_password: str = Field(min_length=8, max_length=256)


class CreateWorkspaceRequest(CedarInputSchema):
    slug: str = Field(min_length=2, max_length=64, pattern=r"^[a-z0-9][a-z0-9-]*$")
    name: str = Field(min_length=1, max_length=128)


class WorkspaceResponse(CedarSchema):
    display_id: DisplayId
    id: UUID
    slug: str
    name: str


class UpsertWorkspaceMemberRequest(CedarInputSchema):
    user_id: UUID
    is_workspace_admin: bool = False


class SetWorkspaceModulesRequest(CedarInputSchema):
    modules: list[ModuleKey]


class WorkspaceMemberResponse(CedarSchema):
    display_id: DisplayId
    workspace_id: UUID
    user_id: UUID
    username: str
    is_workspace_admin: bool
    modules: list[ModuleKey]


class ModuleAccessProbeResponse(CedarSchema):
    workspace_id: UUID
    module: ModuleKey
    allowed: Literal[True] = True

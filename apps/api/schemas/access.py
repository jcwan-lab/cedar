from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import Field

from apps.api.db.serialization import CedarInputSchema, CedarSchema
from apps.api.enums.access import ClientType, ModuleKey


class LoginRequest(CedarInputSchema):
    username: str = Field(min_length=1, max_length=128)
    password: str = Field(min_length=1, max_length=256)
    client_type: ClientType = ClientType.WEB


class WorkspaceSummary(CedarSchema):
    id: UUID
    slug: str
    name: str
    is_workspace_admin: bool
    modules: list[ModuleKey]


class UserProfile(CedarSchema):
    id: UUID
    username: str
    is_active: bool
    is_platform_admin: bool


class AuthSessionResponse(CedarSchema):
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


class CreateWorkspaceRequest(CedarInputSchema):
    slug: str = Field(min_length=2, max_length=64, pattern=r"^[a-z0-9][a-z0-9-]*$")
    name: str = Field(min_length=1, max_length=128)


class WorkspaceResponse(CedarSchema):
    id: UUID
    slug: str
    name: str


class UpsertWorkspaceMemberRequest(CedarInputSchema):
    user_id: UUID
    is_workspace_admin: bool = False


class SetWorkspaceModulesRequest(CedarInputSchema):
    modules: list[ModuleKey]


class WorkspaceMemberResponse(CedarSchema):
    workspace_id: UUID
    user_id: UUID
    username: str
    is_workspace_admin: bool
    modules: list[ModuleKey]


class ModuleAccessProbeResponse(CedarSchema):
    workspace_id: UUID
    module: ModuleKey
    allowed: Literal[True] = True

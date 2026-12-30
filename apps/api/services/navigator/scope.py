from collections.abc import Callable
from dataclasses import dataclass, replace
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from apps.api.core.errors import CedarError
from apps.api.core.settings import NavigatorSettings
from apps.api.db.base import utcnow
from apps.api.db.models.access import (
    SessionRecord,
    User,
    WorkspaceMember,
    WorkspaceModuleGrant,
)
from apps.api.enums.access import ClientType, ModuleKey
from apps.api.enums.navigator import Destination
from apps.api.services.access import AuthenticatedContext
from apps.api.schemas.navigator import ChatEvent


def missing() -> CedarError:
    return CedarError(404, "navigator.not_found", "Not found")


def conflict() -> CedarError:
    return CedarError(
        409, "navigator.conflict", "Refresh and review the latest version"
    )


@dataclass(frozen=True)
class Scope:
    db: Session
    workspace_id: UUID
    auth: AuthenticatedContext
    member_id: UUID
    allowed: set[Destination]
    settings: NavigatorSettings
    emit: Callable[[ChatEvent], None] | None = None

    @property
    def user_id(self) -> UUID:
        return self.auth.user.id

    def refresh(self) -> "Scope":
        self.db.expire_all()
        current = authorize(self.db, self.workspace_id, self.auth, self.settings)
        if self.member_id != current.member_id:
            raise missing()
        return replace(current, emit=self.emit)


def authorize(
    db: Session,
    workspace_id: UUID,
    auth: AuthenticatedContext,
    settings: NavigatorSettings,
) -> Scope:
    if not settings.enabled:
        raise missing()
    if auth.client_type != ClientType.WEB:
        raise CedarError(403, "navigator.web_only", "Web session required")
    session = db.scalar(
        select(SessionRecord)
        .join(User, User.id == SessionRecord.user_id)
        .where(
            SessionRecord.id == auth.session_id,
            SessionRecord.user_id == auth.user.id,
            SessionRecord.revoked_at.is_(None),
            SessionRecord.expires_at > utcnow(),
            User.is_active.is_(True),
        )
    )
    if not session:
        raise CedarError(401, "navigator.unauthenticated", "Session expired")
    if session.active_workspace_id != workspace_id:
        raise conflict()
    member = db.scalar(
        select(WorkspaceMember).where(
            WorkspaceMember.workspace_id == workspace_id,
            WorkspaceMember.user_id == auth.user.id,
        )
    )
    if not member:
        raise missing()
    allowed = {Destination.TASKS, Destination.JOBS}
    if member.is_workspace_admin:
        allowed.update(Destination(module) for module in ModuleKey)
        allowed.add(Destination.ACL)
    else:
        allowed.update(
            Destination(module)
            for module in db.scalars(
                select(WorkspaceModuleGrant.module_key).where(
                    WorkspaceModuleGrant.workspace_id == workspace_id,
                    WorkspaceModuleGrant.user_id == auth.user.id,
                )
            )
        )
    if settings.isolated_actions:
        from apps.api.services.navigator.controlled import isolated_environment

        if not settings.writes_enabled or not isolated_environment(db):
            settings = replace(settings, isolated_actions=False)
    return Scope(db, workspace_id, auth, member.id, allowed, settings)

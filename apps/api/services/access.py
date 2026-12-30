from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from apps.api.core.errors import AccessError
from apps.api.core.settings import get_settings
from apps.api.core.security import (
    generate_token,
    hash_password,
    hash_token,
    login_rate_limiter,
    verify_password,
)
from apps.api.db.models.access import (
    AccessAuditLog,
    OneTimeAuthToken,
    SessionRecord,
    User,
    Workspace,
    WorkspaceMember,
    WorkspaceModuleGrant,
)
from apps.api.db.models.datasets import DatasetFolderMember
from apps.api.db.models.templates import Batch
from apps.api.db.models.workflow import (
    BatchStep,
    StepAttempt,
    StepReservation,
    WorkspaceGroup,
    WorkspaceGroupMember,
)
from apps.api.db.serialization import to_schema
from apps.api.schemas.access import (
    AuthSessionResponse,
    OneTimeTokenResponse,
    UserProfile,
    WorkspaceMemberResponse,
    WorkspaceResponse,
    WorkspaceSummary,
)
from apps.api.enums.access import (
    AccessErrorCode,
    AuditAction,
    AuditTargetType,
    ClientType,
    ModuleKey,
    OneTimeTokenPurpose,
    ORDERED_MODULE_KEYS,
)
from apps.api.enums.workflow import StepAttemptStatus

@dataclass(frozen=True)
class AuthenticatedContext:
    user: UserProfile
    session_id: UUID
    client_type: ClientType
    active_workspace_id: UUID | None
    csrf_token_hash: str | None
    expires_at: datetime


@dataclass(frozen=True)
class IssuedSession:
    response: AuthSessionResponse
    raw_token: str
    raw_csrf_token: str | None


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _audit(
    db: Session,
    actor_user_id: UUID | None,
    action: AuditAction,
    target_type: AuditTargetType,
    target_id: UUID | str,
    scope: str = "",
) -> None:
    db.add(
        AccessAuditLog(
            actor_user_id=actor_user_id,
            action=action.value,
            target_type=target_type.value,
            target_id=str(target_id),
            scope=scope,
        )
    )


def is_active_user(db: Session, user_id: UUID) -> bool:
    """Recheck an externally mapped account on each authenticated request."""
    return db.scalar(select(User.is_active).where(User.id == user_id)) is True


def list_user_workspaces(
    db: Session, user_id: UUID, *, limit: int | None = None, offset: int = 0,
) -> list[WorkspaceSummary]:
    memberships = db.execute(
        select(WorkspaceMember, Workspace)
        .join(Workspace, Workspace.id == WorkspaceMember.workspace_id)
        .where(WorkspaceMember.user_id == user_id)
        .order_by(Workspace.name.asc(), Workspace.id.asc())
        .limit(limit).offset(offset)
    ).all()
    if not memberships:
        return []

    grants = db.execute(
        select(WorkspaceModuleGrant.workspace_id, WorkspaceModuleGrant.module_key).where(
            WorkspaceModuleGrant.user_id == user_id,
            WorkspaceModuleGrant.workspace_id.in_([w.id for _, w in memberships]),
        )
    ).all()
    grant_map: dict[UUID, set[str]] = {}
    for ws_id, mod_key in grants:
        grant_map.setdefault(ws_id, set()).add(mod_key)

    summaries: list[WorkspaceSummary] = []
    for member, workspace in memberships:
        if member.is_workspace_admin:
            modules = list(ORDERED_MODULE_KEYS)
        else:
            allowed = grant_map.get(workspace.id, set())
            modules = [k for k in ORDERED_MODULE_KEYS if k.value in allowed]
        summaries.append(
            WorkspaceSummary(
                display_id=workspace.display_id,
                id=workspace.id,
                slug=workspace.slug,
                name=workspace.name,
                is_workspace_admin=member.is_workspace_admin,
                modules=modules,
            )
        )
    return summaries


def bootstrap_platform_admin(db: Session, username: str, password: str) -> UserProfile:
    existing_admin = db.scalar(
        select(func.count(User.id)).where(User.is_platform_admin.is_(True), User.is_active.is_(True))
    )
    if existing_admin and existing_admin > 0:
        raise AccessError(409, AccessErrorCode.BOOTSTRAP_COMPLETED, "An active platform admin already exists")

    user = User(
        username=username.strip(),
        password_hash=hash_password(password),
        is_active=True,
        is_platform_admin=True,
    )
    db.add(user)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise AccessError(409, AccessErrorCode.USERNAME_TAKEN, "Username is already in use") from exc

    _audit(db, None, AuditAction.USER_BOOTSTRAP_ADMIN, AuditTargetType.USER, user.id, scope=user.username)
    db.commit()
    return to_schema(user, UserProfile)


def login_local_user(
    db: Session,
    username: str,
    password: str,
    client_type: ClientType,
    rate_limit_key: str,
) -> IssuedSession:
    normalized = username.strip()
    if login_rate_limiter.is_limited(rate_limit_key):
        raise AccessError(429, AccessErrorCode.RATE_LIMITED, "Too many failed login attempts")

    user = db.scalar(select(User).where(User.username == normalized))
    if user is None or not user.is_active or not verify_password(user.password_hash, password):
        login_rate_limiter.record_failure(rate_limit_key)
        raise AccessError(401, AccessErrorCode.INVALID_CREDENTIALS, "Invalid credentials")

    login_rate_limiter.reset(rate_limit_key)
    workspaces = list_user_workspaces(db, user.id)
    active_workspace_id = workspaces[0].id if workspaces else None

    auth_settings = get_settings().auth
    raw_token = generate_token()
    raw_csrf = generate_token() if client_type == ClientType.WEB else None
    ttl = auth_settings.web_session_ttl if client_type == ClientType.WEB else auth_settings.cli_session_ttl
    expires_at = _utcnow() + ttl

    session_row = SessionRecord(
        user_id=user.id,
        token_hash=hash_token(raw_token),
        csrf_token_hash=hash_token(raw_csrf) if raw_csrf else None,
        client_type=client_type.value,
        active_workspace_id=active_workspace_id,
        expires_at=expires_at,
    )
    db.add(session_row)
    db.commit()

    response = AuthSessionResponse(
        user=to_schema(user, UserProfile),
        client_type=client_type,
        active_workspace_id=active_workspace_id,
        workspaces=workspaces,
        access_token=raw_token if client_type == ClientType.CLI else None,
        csrf_token=raw_csrf,
        expires_at=expires_at,
    )
    return IssuedSession(response=response, raw_token=raw_token, raw_csrf_token=raw_csrf)


def resolve_session_token(
    db: Session,
    raw_token: str,
    expected_client_type: ClientType | None = None,
) -> AuthenticatedContext:
    token_digest = hash_token(raw_token)
    row = db.execute(
        select(SessionRecord, User)
        .join(User, User.id == SessionRecord.user_id)
        .where(SessionRecord.token_hash == token_digest)
    ).one_or_none()
    if row is None:
        raise AccessError(401, AccessErrorCode.UNAUTHENTICATED, "Authentication required")

    session_row, user = row
    now = _utcnow()
    if session_row.revoked_at is not None or session_row.expires_at <= now or not user.is_active:
        raise AccessError(401, AccessErrorCode.SESSION_INVALID, "Session is expired or revoked")

    session_client_type = ClientType(session_row.client_type)
    if expected_client_type is not None and session_client_type != expected_client_type:
        raise AccessError(401, AccessErrorCode.SESSION_INVALID, "Invalid session credential type")

    return AuthenticatedContext(
        user=to_schema(user, UserProfile),
        session_id=session_row.id,
        client_type=session_client_type,
        active_workspace_id=session_row.active_workspace_id,
        csrf_token_hash=session_row.csrf_token_hash,
        expires_at=session_row.expires_at,
    )


def get_session_summary(db: Session, auth: AuthenticatedContext) -> AuthSessionResponse:
    workspaces = list_user_workspaces(db, auth.user.id)
    valid_ids = {ws.id for ws in workspaces}
    active_workspace_id = auth.active_workspace_id if auth.active_workspace_id in valid_ids else None
    return AuthSessionResponse(
        user=auth.user,
        client_type=auth.client_type,
        active_workspace_id=active_workspace_id,
        workspaces=workspaces,
        expires_at=auth.expires_at,
    )


def revoke_session(db: Session, session_id: UUID) -> None:
    now = _utcnow()
    db.execute(
        update(SessionRecord)
        .where(SessionRecord.id == session_id, SessionRecord.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    db.commit()


def revoke_all_user_sessions(db: Session, user_id: UUID) -> None:
    now = _utcnow()
    db.execute(
        update(SessionRecord)
        .where(SessionRecord.user_id == user_id, SessionRecord.revoked_at.is_(None))
        .values(revoked_at=now)
    )


def switch_active_workspace(db: Session, auth: AuthenticatedContext, workspace_id: UUID) -> AuthSessionResponse:
    membership = db.scalar(
        select(WorkspaceMember).where(
            WorkspaceMember.workspace_id == workspace_id,
            WorkspaceMember.user_id == auth.user.id,
        )
    )
    if membership is None:
        raise AccessError(404, AccessErrorCode.WORKSPACE_NOT_FOUND, "Workspace not found")

    db.execute(
        update(SessionRecord)
        .where(SessionRecord.id == auth.session_id)
        .values(active_workspace_id=workspace_id)
    )
    if auth.active_workspace_id != workspace_id:
        from apps.api.db.models.navigator import ActionRow
        db.execute(update(ActionRow).where(ActionRow.session_id==auth.session_id,
            ActionRow.state=="pending_confirmation").values(state="stale",payload=None))
    db.commit()

    updated = AuthenticatedContext(
        user=auth.user,
        session_id=auth.session_id,
        client_type=auth.client_type,
        active_workspace_id=workspace_id,
        csrf_token_hash=auth.csrf_token_hash,
        expires_at=auth.expires_at,
    )
    return get_session_summary(db, updated)


def create_user(
    db: Session,
    actor_user_id: UUID,
    username: str,
    password: str,
    is_platform_admin: bool = False,
) -> UserProfile:
    user = User(
        username=username.strip(),
        password_hash=hash_password(password),
        is_active=True,
        is_platform_admin=is_platform_admin,
    )
    db.add(user)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise AccessError(409, AccessErrorCode.USERNAME_TAKEN, "Username is already in use") from exc

    _audit(db, actor_user_id, AuditAction.USER_CREATE, AuditTargetType.USER, user.id, scope=user.username)
    db.commit()
    return to_schema(user, UserProfile)


def deactivate_user(db: Session, actor_user_id: UUID, target_user_id: UUID) -> UserProfile:
    user = db.get(User, target_user_id)
    if user is None:
        raise AccessError(404, AccessErrorCode.USER_NOT_FOUND, "User not found")

    if user.is_platform_admin and user.is_active:
        active_admins = db.scalar(
            select(func.count(User.id)).where(User.is_platform_admin.is_(True), User.is_active.is_(True))
        )
        if (active_admins or 0) <= 1:
            raise AccessError(
                409,
                AccessErrorCode.LAST_PLATFORM_ADMIN,
                "Cannot deactivate the last active platform admin",
            )

    user.is_active = False
    revoke_all_user_sessions(db, user.id)
    _audit(db, actor_user_id, AuditAction.USER_DEACTIVATE, AuditTargetType.USER, user.id)
    db.commit()
    return to_schema(user, UserProfile)


def reset_user_password(db: Session, actor_user_id: UUID, target_user_id: UUID, new_password: str) -> UserProfile:
    user = db.get(User, target_user_id)
    if user is None:
        raise AccessError(404, AccessErrorCode.USER_NOT_FOUND, "User not found")

    user.password_hash = hash_password(new_password)
    revoke_all_user_sessions(db, user.id)
    _audit(db, actor_user_id, AuditAction.USER_RESET_PASSWORD, AuditTargetType.USER, user.id)
    db.commit()
    return to_schema(user, UserProfile)


def create_workspace(db: Session, actor_user_id: UUID, slug: str, name: str) -> WorkspaceResponse:
    workspace = Workspace(slug=slug.strip(), name=name.strip())
    db.add(workspace)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise AccessError(409, AccessErrorCode.WORKSPACE_SLUG_TAKEN, "Workspace slug is already in use") from exc

    _audit(db, actor_user_id, AuditAction.WORKSPACE_CREATE, AuditTargetType.WORKSPACE, workspace.id, scope=workspace.slug)
    db.commit()
    return to_schema(workspace, WorkspaceResponse)


def _get_workspace_member_response(db: Session, workspace_id: UUID, user_id: UUID) -> WorkspaceMemberResponse:
    member, user = db.execute(
        select(WorkspaceMember, User)
        .join(User, User.id == WorkspaceMember.user_id)
        .where(WorkspaceMember.workspace_id == workspace_id, WorkspaceMember.user_id == user_id)
    ).one()
    if member.is_workspace_admin:
        modules = list(ORDERED_MODULE_KEYS)
    else:
        granted = set(
            db.scalars(
                select(WorkspaceModuleGrant.module_key).where(
                    WorkspaceModuleGrant.workspace_id == workspace_id,
                    WorkspaceModuleGrant.user_id == user_id,
                )
            ).all()
        )
        modules = [k for k in ORDERED_MODULE_KEYS if k.value in granted]
    return WorkspaceMemberResponse(
        display_id=user.display_id,
        workspace_id=workspace_id,
        user_id=user.id,
        username=user.username,
        is_workspace_admin=member.is_workspace_admin,
        modules=modules,
    )


def upsert_workspace_member(
    db: Session,
    actor_user_id: UUID,
    workspace_id: UUID,
    target_user_id: UUID,
    is_workspace_admin: bool,
) -> WorkspaceMemberResponse:
    if db.get(Workspace, workspace_id) is None:
        raise AccessError(404, AccessErrorCode.WORKSPACE_NOT_FOUND, "Workspace not found")
    if db.get(User, target_user_id) is None:
        raise AccessError(404, AccessErrorCode.USER_NOT_FOUND, "User not found")

    member = db.scalar(
        select(WorkspaceMember).where(
            WorkspaceMember.workspace_id == workspace_id,
            WorkspaceMember.user_id == target_user_id,
        )
    )
    if member is None:
        member = WorkspaceMember(
            workspace_id=workspace_id,
            user_id=target_user_id,
            is_workspace_admin=is_workspace_admin,
        )
        db.add(member)
    else:
        member.is_workspace_admin = is_workspace_admin

    _audit(
        db,
        actor_user_id,
        AuditAction.WORKSPACE_MEMBER_UPSERT,
        AuditTargetType.WORKSPACE_MEMBER,
        f"{workspace_id}:{target_user_id}",
        scope=f"admin={is_workspace_admin}",
    )
    db.commit()
    return _get_workspace_member_response(db, workspace_id, target_user_id)


def remove_workspace_member(db: Session, actor_user_id: UUID, workspace_id: UUID, target_user_id: UUID) -> None:
    member = db.scalar(
        select(WorkspaceMember).where(
            WorkspaceMember.workspace_id == workspace_id,
            WorkspaceMember.user_id == target_user_id,
        ).with_for_update()
    )
    if member is None:
        raise AccessError(404, AccessErrorCode.MEMBER_NOT_FOUND, "Workspace member not found")

    now = _utcnow()

    # 1. Clean up module grants, dataset folder memberships, workspace groups, and direct assignments atomically
    db.execute(
        delete(WorkspaceModuleGrant).where(
            WorkspaceModuleGrant.workspace_id == workspace_id,
            WorkspaceModuleGrant.user_id == target_user_id,
        )
    )
    db.execute(
        delete(DatasetFolderMember).where(
            DatasetFolderMember.workspace_id == workspace_id,
            DatasetFolderMember.user_id == target_user_id,
        )
    )
    ws_group_ids = select(WorkspaceGroup.id).where(WorkspaceGroup.workspace_id == workspace_id)
    db.execute(
        delete(WorkspaceGroupMember).where(
            WorkspaceGroupMember.user_id == target_user_id,
            WorkspaceGroupMember.group_id.in_(ws_group_ids),
        )
    )
    for batch in db.scalars(select(Batch).where(
        Batch.workspace_id == workspace_id, Batch.reviewer_user_ids.bool_op("?")(str(target_user_id)),
    ).with_for_update()):
        batch.reviewer_user_ids = [u for u in batch.reviewer_user_ids if u != str(target_user_id)]
    for step in db.scalars(select(BatchStep).join(Batch).where(
        Batch.workspace_id == workspace_id, BatchStep.assigned_user_ids.bool_op("?")(str(target_user_id)),
    ).with_for_update(of=BatchStep)):
        step.assigned_user_ids = [u for u in step.assigned_user_ids if u != str(target_user_id)]

    # 2. Release in-flight step attempt leases & personal designations (preserving drafts) and reservations
    held_attempts = list(
        db.scalars(
            select(StepAttempt)
            .where(
                StepAttempt.workspace_id == workspace_id,
                StepAttempt.status.in_((StepAttemptStatus.READY.value, StepAttemptStatus.IN_PROGRESS.value)),
                or_(
                    StepAttempt.lease_holder_id == target_user_id,
                    StepAttempt.designated_user_id == target_user_id,
                ),
            )
            .with_for_update()
        ).all()
    )
    for attempt in held_attempts:
        if attempt.status == StepAttemptStatus.IN_PROGRESS.value and attempt.lease_holder_id == target_user_id:
            attempt.status = StepAttemptStatus.READY.value
            attempt.lease_holder_id = None
            attempt.lease_expires_at = None
            attempt.lease_generation += 1
            attempt.updated_at = now
        if attempt.designated_user_id == target_user_id:
            attempt.designated_user_id = None
            attempt.updated_at = now

    ws_attempt_ids = select(StepAttempt.id).where(StepAttempt.workspace_id == workspace_id)
    db.execute(
        update(StepReservation)
        .where(
            StepReservation.user_id == target_user_id,
            StepReservation.released_at.is_(None),
            StepReservation.attempt_id.in_(ws_attempt_ids),
        )
        .values(released_at=now)
    )

    db.delete(member)
    db.execute(
        update(SessionRecord)
        .where(
            SessionRecord.user_id == target_user_id,
            SessionRecord.active_workspace_id == workspace_id,
        )
        .values(active_workspace_id=None)
    )
    _audit(
        db,
        actor_user_id,
        AuditAction.WORKSPACE_MEMBER_REMOVE,
        AuditTargetType.WORKSPACE_MEMBER,
        f"{workspace_id}:{target_user_id}",
    )
    db.commit()


def set_workspace_member_modules(
    db: Session,
    actor_user_id: UUID,
    workspace_id: UUID,
    target_user_id: UUID,
    modules: list[ModuleKey],
) -> WorkspaceMemberResponse:
    member = db.scalar(
        select(WorkspaceMember).where(
            WorkspaceMember.workspace_id == workspace_id,
            WorkspaceMember.user_id == target_user_id,
        )
    )
    if member is None:
        raise AccessError(404, AccessErrorCode.MEMBER_NOT_FOUND, "Workspace member not found")

    unique_modules = [m for m in ORDERED_MODULE_KEYS if m in set(modules)]
    db.execute(
        delete(WorkspaceModuleGrant).where(
            WorkspaceModuleGrant.workspace_id == workspace_id,
            WorkspaceModuleGrant.user_id == target_user_id,
        )
    )
    for mod in unique_modules:
        db.add(
            WorkspaceModuleGrant(
                workspace_id=workspace_id,
                user_id=target_user_id,
                module_key=mod.value,
                granted_by=actor_user_id,
            )
        )

    _audit(
        db,
        actor_user_id,
        AuditAction.WORKSPACE_MODULES_SET,
        AuditTargetType.WORKSPACE_MEMBER,
        f"{workspace_id}:{target_user_id}",
        scope=",".join(m.value for m in unique_modules),
    )
    db.commit()
    return _get_workspace_member_response(db, workspace_id, target_user_id)


def list_users(db: Session) -> list[UserProfile]:
    rows = list(db.scalars(select(User).order_by(User.username.asc())).all())
    return [to_schema(u, UserProfile) for u in rows]


def activate_user(db: Session, *, actor_user_id: UUID, target_user_id: UUID) -> UserProfile:
    user = db.get(User, target_user_id)
    if user is None:
        raise AccessError(404, AccessErrorCode.USER_NOT_FOUND, "User not found")
    user.is_active = True
    _audit(db, actor_user_id, AuditAction.USER_ACTIVATE, AuditTargetType.USER, user.id, scope="reactivated")
    db.commit()
    return to_schema(user, UserProfile)


def invite_user(
    db: Session,
    *,
    actor_user_id: UUID,
    username: str,
    is_platform_admin: bool = False,
    ttl_minutes: int = 1440,
) -> OneTimeTokenResponse:
    """Create a pending (inactive) user and issue a one-time time-limited invite token."""
    user = User(
        username=username.strip(),
        password_hash=hash_password(generate_token()),
        is_active=False,
        is_platform_admin=is_platform_admin,
    )
    db.add(user)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise AccessError(409, AccessErrorCode.USERNAME_TAKEN, "Username is already in use") from exc

    now = _utcnow()
    raw_token = generate_token()
    expires_at = now + timedelta(minutes=ttl_minutes)
    db.add(
        OneTimeAuthToken(
            user_id=user.id,
            token_hash=hash_token(raw_token),
            purpose=OneTimeTokenPurpose.INVITE.value,
            expires_at=expires_at,
            created_by=actor_user_id,
        )
    )
    _audit(db, actor_user_id, AuditAction.USER_INVITE, AuditTargetType.USER, user.id, scope=user.username)
    db.commit()
    return OneTimeTokenResponse(
        user=to_schema(user, UserProfile),
        purpose=OneTimeTokenPurpose.INVITE,
        token=raw_token,
        expires_at=expires_at,
    )


def issue_password_reset_token(
    db: Session,
    *,
    actor_user_id: UUID,
    target_user_id: UUID,
    ttl_minutes: int = 60,
) -> OneTimeTokenResponse:
    """Issue a one-time time-limited password reset token (supersedes any unused reset tokens)."""
    user = db.get(User, target_user_id)
    if user is None:
        raise AccessError(404, AccessErrorCode.USER_NOT_FOUND, "User not found")

    now = _utcnow()
    db.execute(
        update(OneTimeAuthToken)
        .where(
            OneTimeAuthToken.user_id == user.id,
            OneTimeAuthToken.purpose == OneTimeTokenPurpose.PASSWORD_RESET.value,
            OneTimeAuthToken.used_at.is_(None),
        )
        .values(used_at=now)
    )
    raw_token = generate_token()
    expires_at = now + timedelta(minutes=ttl_minutes)
    db.add(
        OneTimeAuthToken(
            user_id=user.id,
            token_hash=hash_token(raw_token),
            purpose=OneTimeTokenPurpose.PASSWORD_RESET.value,
            expires_at=expires_at,
            created_by=actor_user_id,
        )
    )
    _audit(db, actor_user_id, AuditAction.PASSWORD_RESET_TOKEN, AuditTargetType.USER, user.id)
    db.commit()
    return OneTimeTokenResponse(
        user=to_schema(user, UserProfile),
        purpose=OneTimeTokenPurpose.PASSWORD_RESET,
        token=raw_token,
        expires_at=expires_at,
    )


def redeem_one_time_token(db: Session, *, raw_token: str, new_password: str) -> UserProfile:
    """Redeem an invite or password_reset token once, set password, and revoke existing sessions."""
    now = _utcnow()
    digest = hash_token(raw_token.strip())
    token_row = db.scalar(
        select(OneTimeAuthToken)
        .where(OneTimeAuthToken.token_hash == digest)
        .with_for_update()
    )
    if token_row is None or token_row.used_at is not None or token_row.expires_at <= now:
        raise AccessError(400, AccessErrorCode.INVALID_CREDENTIALS, "Token is invalid, expired, or already used")

    user = db.get(User, token_row.user_id)
    if user is None:
        raise AccessError(404, AccessErrorCode.USER_NOT_FOUND, "User not found")

    if token_row.purpose == OneTimeTokenPurpose.INVITE.value:
        user.is_active = True
        audit_action = AuditAction.USER_ACTIVATE
        audit_scope = "invite_redeemed"
    else:
        if not user.is_active:
            raise AccessError(403, AccessErrorCode.INVALID_CREDENTIALS, "User account is inactive")
        audit_action = AuditAction.USER_RESET_PASSWORD
        audit_scope = "reset_token_redeemed"

    user.password_hash = hash_password(new_password)
    token_row.used_at = now
    revoke_all_user_sessions(db, user.id)
    _audit(db, user.id, audit_action, AuditTargetType.USER, user.id, scope=audit_scope)
    db.commit()
    return to_schema(user, UserProfile)


def list_workspaces(db: Session) -> list[WorkspaceResponse]:
    rows = list(db.scalars(select(Workspace).order_by(Workspace.name.asc())).all())
    return [to_schema(w, WorkspaceResponse) for w in rows]


def list_workspace_members(db: Session, workspace_id: UUID) -> list[WorkspaceMemberResponse]:
    ws = db.get(Workspace, workspace_id)
    if ws is None:
        raise AccessError(404, AccessErrorCode.WORKSPACE_NOT_FOUND, "Workspace not found")
    rows = db.execute(
        select(WorkspaceMember, User)
        .join(User, User.id == WorkspaceMember.user_id)
        .where(WorkspaceMember.workspace_id == workspace_id)
        .order_by(User.username.asc())
    ).all()
    grants = db.execute(
        select(WorkspaceModuleGrant.user_id, WorkspaceModuleGrant.module_key).where(
            WorkspaceModuleGrant.workspace_id == workspace_id
        )
    ).all()
    grant_map: dict[UUID, set[str]] = {}
    for uid, mkey in grants:
        grant_map.setdefault(uid, set()).add(mkey)
    out: list[WorkspaceMemberResponse] = []
    for member, user in rows:
        mods = (
            list(ORDERED_MODULE_KEYS)
            if member.is_workspace_admin
            else [k for k in ORDERED_MODULE_KEYS if k.value in grant_map.get(user.id, set())]
        )
        out.append(
            WorkspaceMemberResponse(
                display_id=user.display_id,
                workspace_id=workspace_id,
                user_id=user.id,
                username=user.username,
                is_workspace_admin=member.is_workspace_admin,
                modules=mods,
            )
        )
    return out


def assert_workspace_member(db: Session, user_id: UUID, workspace_id: UUID) -> None:
    member = db.scalar(
        select(WorkspaceMember.id).where(
            WorkspaceMember.workspace_id == workspace_id,
            WorkspaceMember.user_id == user_id,
        )
    )
    if member is None:
        raise AccessError(404, AccessErrorCode.WORKSPACE_NOT_FOUND, "Workspace not found")


def assert_workspace_admin(db: Session, user_id: UUID, workspace_id: UUID) -> None:
    member = db.scalar(
        select(WorkspaceMember).where(
            WorkspaceMember.workspace_id == workspace_id,
            WorkspaceMember.user_id == user_id,
        )
    )
    if member is None:
        raise AccessError(404, AccessErrorCode.WORKSPACE_NOT_FOUND, "Workspace not found")
    if not member.is_workspace_admin:
        raise AccessError(403, AccessErrorCode.WORKSPACE_ADMIN_REQUIRED, "Workspace admin permission required")


def assert_workspace_module_access(db: Session, user_id: UUID, workspace_id: UUID, module_key: ModuleKey) -> None:
    member = db.scalar(
        select(WorkspaceMember).where(
            WorkspaceMember.workspace_id == workspace_id,
            WorkspaceMember.user_id == user_id,
        )
    )
    if member is None:
        raise AccessError(404, AccessErrorCode.WORKSPACE_NOT_FOUND, "Workspace not found")
    if member.is_workspace_admin:
        return

    grant = db.scalar(
        select(WorkspaceModuleGrant.id).where(
            WorkspaceModuleGrant.workspace_id == workspace_id,
            WorkspaceModuleGrant.user_id == user_id,
            WorkspaceModuleGrant.module_key == module_key.value,
        )
    )
    if grant is None:
        raise AccessError(
            403,
            AccessErrorCode.MODULE_FORBIDDEN,
            f"Module '{module_key.value}' is not enabled for this member",
        )


def assert_workspace_any_module_access(
    db: Session,
    user_id: UUID,
    workspace_id: UUID,
    module_keys: tuple[ModuleKey, ...],
) -> None:
    member = db.scalar(
        select(WorkspaceMember).where(
            WorkspaceMember.workspace_id == workspace_id,
            WorkspaceMember.user_id == user_id,
        )
    )
    if member is None:
        raise AccessError(404, AccessErrorCode.WORKSPACE_NOT_FOUND, "Workspace not found")
    if member.is_workspace_admin:
        return

    allowed_values = [m.value for m in module_keys]
    grant = db.scalar(
        select(WorkspaceModuleGrant.id).where(
            WorkspaceModuleGrant.workspace_id == workspace_id,
            WorkspaceModuleGrant.user_id == user_id,
            WorkspaceModuleGrant.module_key.in_(allowed_values),
        ).limit(1)
    )
    if grant is None:
        names = ", ".join(allowed_values)
        raise AccessError(
            403,
            AccessErrorCode.MODULE_FORBIDDEN,
            f"Requires one of modules ({names}) to access this resource",
        )

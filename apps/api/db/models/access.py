from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from apps.api.db.base import Base, CreatedAtMixin, DisplayIdMixin, TimestampMixin, UUIDPrimaryKeyMixin
from apps.api.enums.access import ClientType, ModuleKey, OneTimeTokenPurpose

_MODULE_SQL_LIST = ", ".join(f"'{m.value}'" for m in ModuleKey)
_CLIENT_TYPE_SQL_LIST = ", ".join(f"'{c.value}'" for c in ClientType)
_TOKEN_PURPOSE_SQL_LIST = ", ".join(f"'{p.value}'" for p in OneTimeTokenPurpose)


class User(DisplayIdMixin, UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "users"

    username: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, index=True)
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_platform_admin: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class Workspace(DisplayIdMixin, UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "workspaces"

    slug: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)


class WorkspaceMember(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "workspace_members"
    __table_args__ = (
        UniqueConstraint("workspace_id", "user_id", name="uq_workspace_members_ws_user"),
    )

    workspace_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    is_workspace_admin: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class WorkspaceModuleGrant(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "workspace_module_grants"
    __table_args__ = (
        UniqueConstraint("workspace_id", "user_id", "module_key", name="uq_ws_module_grants_key"),
        CheckConstraint(f"module_key IN ({_MODULE_SQL_LIST})", name="ck_ws_module_grants_valid_key"),
    )

    workspace_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    module_key: Mapped[str] = mapped_column(String(32), nullable=False)
    granted_by: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)


class SessionRecord(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "sessions"
    __table_args__ = (
        CheckConstraint(f"client_type IN ({_CLIENT_TYPE_SQL_LIST})", name="ck_sessions_client_type"),
        Index("ix_sessions_user_active", "user_id", "revoked_at"),
    )

    user_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    csrf_token_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    client_type: Mapped[str] = mapped_column(String(16), nullable=False)
    active_workspace_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("workspaces.id", ondelete="SET NULL"), nullable=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AccessAuditLog(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "access_audit_logs"

    actor_user_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    target_type: Mapped[str] = mapped_column(String(32), nullable=False)
    target_id: Mapped[str] = mapped_column(String(128), nullable=False)
    scope: Mapped[str] = mapped_column(Text, nullable=False, default="")


class OneTimeAuthToken(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "one_time_auth_tokens"
    __table_args__ = (
        CheckConstraint(f"purpose IN ({_TOKEN_PURPOSE_SQL_LIST})", name="ck_one_time_auth_tokens_purpose"),
        UniqueConstraint("token_hash"),
        Index("ix_one_time_auth_tokens_user_purpose", "user_id", "purpose", "used_at"),
    )

    user_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    purpose: Mapped[str] = mapped_column(String(32), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

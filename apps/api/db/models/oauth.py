"""Persistence for CEDAR-issued OAuth credentials. No raw codes or tokens."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from apps.api.db.base import Base, CreatedAtMixin, UUIDPrimaryKeyMixin


class OAuthClient(CreatedAtMixin, Base):
    """An explicitly registered confidential application, not a CEDAR user."""

    __tablename__ = "oauth_clients"
    __table_args__ = (
        CheckConstraint("btrim(client_id) <> '' AND btrim(name) <> ''", name="ck_oauth_client_identity"),
        CheckConstraint(
            "cardinality(redirect_uris) > 0 AND array_ndims(redirect_uris) = 1 "
            "AND array_position(redirect_uris, NULL) IS NULL AND NOT ('' = ANY(redirect_uris))",
            name="ck_oauth_client_redirects",
        ),
        CheckConstraint("secret_hash ~ '^[0-9a-f]{64}$'", name="ck_oauth_client_secret"),
        CheckConstraint("allowed_scope = 'cedar.read'", name="ck_oauth_client_scope"),
    )

    client_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    name: Mapped[str] = mapped_column(String(128))
    secret_hash: Mapped[str] = mapped_column(Text)
    redirect_uris: Mapped[list[str]] = mapped_column(ARRAY(Text))
    allowed_scope: Mapped[str] = mapped_column(String(64), default="cedar.read")
    disabled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class OAuthGrant(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """One consent and its refresh-token family survive the browser session."""

    __tablename__ = "oauth_grants"
    __table_args__ = (
        UniqueConstraint("id", "client_id", "user_id", "resource", "scope", name="uq_oauth_grant_binding"),
        CheckConstraint("scope = 'cedar.read'", name="ck_oauth_grant_scope"),
        CheckConstraint("btrim(resource) <> ''", name="ck_oauth_grant_resource"),
        CheckConstraint("expires_at > created_at", name="ck_oauth_grant_expiry"),
        Index("ix_oauth_grants_user_client", "user_id", "client_id"),
    )

    client_id: Mapped[str] = mapped_column(ForeignKey("oauth_clients.client_id", ondelete="RESTRICT"))
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    resource: Mapped[str] = mapped_column(String(512))
    scope: Mapped[str] = mapped_column(String(64), default="cedar.read")
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class OAuthAuthorizationRequest(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """Short-lived browser flow. A decision is bound to the authenticated user."""

    __tablename__ = "oauth_authorization_requests"
    __table_args__ = (
        ForeignKeyConstraint(
            ["grant_id", "client_id", "user_id", "resource", "scope"],
            [
                "oauth_grants.id",
                "oauth_grants.client_id",
                "oauth_grants.user_id",
                "oauth_grants.resource",
                "oauth_grants.scope",
            ],
            name="fk_oauth_request_grant_binding",
            ondelete="CASCADE",
        ),
        CheckConstraint(
            "(decided_at IS NULL AND grant_id IS NULL) OR "
            "(decided_at IS NOT NULL AND user_id IS NOT NULL AND decided_at >= created_at AND decided_at < expires_at)",
            name="ck_oauth_request_decision",
        ),
        CheckConstraint("expires_at > created_at", name="ck_oauth_request_expiry"),
        CheckConstraint("scope = 'cedar.read'", name="ck_oauth_request_scope"),
        CheckConstraint("btrim(resource) <> '' AND btrim(redirect_uri) <> ''", name="ck_oauth_request_targets"),
        CheckConstraint("code_challenge ~ '^[A-Za-z0-9_-]{43}$'", name="ck_oauth_request_s256"),
        CheckConstraint("browser_binding_hash ~ '^[0-9a-f]{64}$'", name="ck_oauth_request_browser"),
    )

    client_id: Mapped[str] = mapped_column(ForeignKey("oauth_clients.client_id", ondelete="RESTRICT"))
    user_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    grant_id: Mapped[UUID | None] = mapped_column(unique=True)
    browser_binding_hash: Mapped[str] = mapped_column(String(64))
    redirect_uri: Mapped[str] = mapped_column(Text)
    state: Mapped[str | None] = mapped_column(Text)
    resource: Mapped[str] = mapped_column(String(512))
    scope: Mapped[str] = mapped_column(String(64), default="cedar.read")
    code_challenge: Mapped[str] = mapped_column(String(43))  # S256 only.
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class OAuthAuthorizationCode(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """The approved request supplies redirect URI, PKCE challenge and grant binding."""

    __tablename__ = "oauth_authorization_codes"
    __table_args__ = (
        CheckConstraint("code_hash ~ '^[0-9a-f]{64}$'", name="ck_oauth_code_hash"),
        CheckConstraint("expires_at > created_at", name="ck_oauth_code_expiry"),
        CheckConstraint(
            "consumed_at >= created_at AND consumed_at < expires_at", name="ck_oauth_code_consumption"
        ),
    )

    grant_id: Mapped[UUID] = mapped_column(
        ForeignKey("oauth_authorization_requests.grant_id", ondelete="CASCADE"),
        unique=True,
    )
    code_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class OAuthRefreshToken(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """A grant has one root and at most one replacement per token."""

    __tablename__ = "oauth_refresh_tokens"
    __table_args__ = (
        UniqueConstraint("grant_id", "id", name="uq_oauth_refresh_grant_token"),
        ForeignKeyConstraint(
            ["grant_id", "previous_id"],
            ["oauth_refresh_tokens.grant_id", "oauth_refresh_tokens.id"],
            name="fk_oauth_refresh_previous",
        ),
        Index("uq_oauth_refresh_root", "grant_id", unique=True, postgresql_where=text("previous_id IS NULL")),
        Index(
            "uq_oauth_refresh_current",
            "grant_id",
            unique=True,
            postgresql_where=text("rotated_at IS NULL AND revoked_at IS NULL"),
        ),
        CheckConstraint("previous_id <> id", name="ck_oauth_refresh_parent"),
        CheckConstraint("token_hash ~ '^[0-9a-f]{64}$'", name="ck_oauth_refresh_hash"),
        CheckConstraint("expires_at > created_at", name="ck_oauth_refresh_expiry"),
        CheckConstraint(
            "rotated_at >= created_at AND rotated_at < expires_at", name="ck_oauth_refresh_rotation"
        ),
    )

    grant_id: Mapped[UUID] = mapped_column(ForeignKey("oauth_grants.id", ondelete="CASCADE"))
    previous_id: Mapped[UUID | None] = mapped_column(unique=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    rotated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

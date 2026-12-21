"""Load SDK credentials and exchange them atomically in a fresh transaction."""

from datetime import datetime, timedelta
from uuid import UUID

from mcp.server.auth.provider import AuthorizationCode, RefreshToken
from mcp.shared.auth import OAuthToken
from pydantic import AnyUrl
from sqlalchemy import any_, select, update
from sqlalchemy.orm import Session

from apps.api.core.security import generate_token, hash_token
from apps.api.db.base import utcnow
from apps.api.db.models import (
    OAuthAuthorizationCode,
    OAuthAuthorizationRequest,
    OAuthClient,
    OAuthGrant,
    OAuthRefreshToken,
    User,
)
from apps.api.schemas.oauth import READ_SCOPE
from apps.api.services.oauth.signing import TokenSigner

ACCESS_TTL = timedelta(minutes=15)


def load_code(db: Session, client_id: str, raw: str, resource: str) -> AuthorizationCode | None:
    row = db.execute(
        select(OAuthAuthorizationCode, OAuthAuthorizationRequest)
        .join(OAuthAuthorizationRequest, OAuthAuthorizationRequest.grant_id == OAuthAuthorizationCode.grant_id)
        .where(
            OAuthAuthorizationCode.code_hash == hash_token(raw),
            OAuthAuthorizationCode.consumed_at.is_(None),
            OAuthAuthorizationCode.expires_at > utcnow(),
            OAuthAuthorizationRequest.client_id == client_id,
            OAuthAuthorizationRequest.resource == resource,
        )
    ).one_or_none()
    if row is None:
        return None
    code, request = row
    return AuthorizationCode(
        code=raw,
        client_id=client_id,
        scopes=[request.scope],
        expires_at=code.expires_at.timestamp(),
        code_challenge=request.code_challenge,
        redirect_uri=AnyUrl(request.redirect_uri),
        redirect_uri_provided_explicitly=True,
        resource=resource,
        subject=str(request.user_id),
    )


def load_refresh(db: Session, client_id: str, raw: str, resource: str) -> RefreshToken | None:
    # A rotated credential must reach the locked exchange to trigger replay handling.
    grant = db.scalar(
        select(OAuthGrant)
        .join(OAuthRefreshToken)
        .where(
            OAuthRefreshToken.token_hash == hash_token(raw),
            OAuthGrant.client_id == client_id,
            OAuthGrant.resource == resource,
            OAuthGrant.revoked_at.is_(None),
        )
    )
    if not grant:
        return None
    return RefreshToken(
        token=raw, client_id=client_id, scopes=[grant.scope], resource=resource, subject=str(grant.user_id)
    )


def _lock_grant(db: Session, grant_id: UUID, client_id: str, resource: str) -> OAuthGrant | None:
    grant = db.scalar(
        select(OAuthGrant)
        .where(
            OAuthGrant.id == grant_id,
            OAuthGrant.client_id == client_id,
            OAuthGrant.resource == resource,
            OAuthGrant.scope == READ_SCOPE,
            OAuthGrant.revoked_at.is_(None),
        )
        .with_for_update()
    )
    if not grant:
        return None
    # Prevent client disablement or user deactivation during signing.
    active = db.scalar(
        select(OAuthClient.client_id)
        .join(OAuthGrant, OAuthGrant.client_id == OAuthClient.client_id)
        .join(User, User.id == OAuthGrant.user_id)
        .where(
            OAuthGrant.id == grant.id,
            OAuthClient.disabled_at.is_(None),
            OAuthClient.allowed_scope == grant.scope,
            User.is_active.is_(True),
        )
        .with_for_update(read=True, of=[OAuthClient, User])
    )
    return grant if active and grant.expires_at > utcnow() else None


def _issue(
    db: Session, signer: TokenSigner, grant: OAuthGrant, now: datetime, previous_id: UUID | None
) -> OAuthToken:
    issued = int(now.timestamp())
    expires = int(min(grant.expires_at, now + ACCESS_TTL).timestamp())
    refresh = generate_token()
    token = signer.sign(grant, issued, expires)
    db.add(
        OAuthRefreshToken(
            grant_id=grant.id,
            previous_id=previous_id,
            token_hash=hash_token(refresh),
            created_at=now,
            expires_at=grant.expires_at,
        )
    )
    return OAuthToken(access_token=token, refresh_token=refresh, expires_in=expires - issued, scope=grant.scope)


def exchange_code(
    db: Session, signer: TokenSigner, client_id: str, resource: str, verified: AuthorizationCode
) -> OAuthToken | None:
    digest = hash_token(verified.code)
    grant_id = db.scalar(
        select(OAuthAuthorizationCode.grant_id).where(OAuthAuthorizationCode.code_hash == digest)
    )
    if not grant_id:
        return None
    grant = _lock_grant(db, grant_id, client_id, resource)
    if not grant or str(grant.user_id) != verified.subject:
        return None
    # Bind the SDK's S256 verification to the original challenge and exact registered callback.
    request_id = db.scalar(
        select(OAuthAuthorizationRequest.id)
        .join(OAuthClient)
        .where(
            OAuthAuthorizationRequest.grant_id == grant.id,
            OAuthAuthorizationRequest.redirect_uri == str(verified.redirect_uri),
            OAuthAuthorizationRequest.redirect_uri == any_(OAuthClient.redirect_uris),
            OAuthAuthorizationRequest.code_challenge == verified.code_challenge,
        )
        .with_for_update(read=True, of=OAuthAuthorizationRequest)
    )
    now = utcnow()
    if not request_id or int(grant.expires_at.timestamp()) <= int(now.timestamp()):
        return None
    consumed = db.scalar(
        update(OAuthAuthorizationCode)
        .where(
            OAuthAuthorizationCode.code_hash == digest,
            OAuthAuthorizationCode.grant_id == grant.id,
            OAuthAuthorizationCode.expires_at > now,
            OAuthAuthorizationCode.consumed_at.is_(None),
        )
        .values(consumed_at=now)
        .returning(OAuthAuthorizationCode.id)
    )
    if not consumed:
        return None
    return _issue(db, signer, grant, now, None)


def rotate_refresh(
    db: Session, signer: TokenSigner, client_id: str, resource: str, verified: RefreshToken
) -> OAuthToken | None:
    digest = hash_token(verified.token)
    grant_id = db.scalar(select(OAuthRefreshToken.grant_id).where(OAuthRefreshToken.token_hash == digest))
    if not grant_id:
        return None
    grant = _lock_grant(db, grant_id, client_id, resource)
    if not grant or str(grant.user_id) != verified.subject:
        return None
    old = db.scalar(
        select(OAuthRefreshToken)
        .where(
            OAuthRefreshToken.token_hash == digest,
            OAuthRefreshToken.grant_id == grant.id,
        )
        .with_for_update()
    )
    now = utcnow()
    if not old:
        return None
    if old.rotated_at is not None:
        # Commit revocation before returning invalid_grant to the client.
        grant.revoked_at = now
        db.execute(
            update(OAuthRefreshToken)
            .where(OAuthRefreshToken.grant_id == grant.id, OAuthRefreshToken.revoked_at.is_(None))
            .values(revoked_at=now)
        )
        return None
    if old.revoked_at or old.expires_at <= now or int(grant.expires_at.timestamp()) <= int(now.timestamp()):
        return None
    old.rotated_at = now
    db.flush()
    return _issue(db, signer, grant, now, old.id)

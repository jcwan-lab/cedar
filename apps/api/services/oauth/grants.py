"""Grant ownership, live access checks and revocation across all token generations."""

from uuid import UUID

from mcp.server.auth.provider import AccessToken, RefreshToken
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from apps.api.core.security import hash_token
from apps.api.db.base import utcnow
from apps.api.db.models import OAuthClient, OAuthGrant, OAuthRefreshToken, User
from apps.api.schemas.oauth import GrantList, GrantSummary
from apps.api.services.oauth.signing import AccessVerifier

PAGE_SIZE = 20


def list_grants(db: Session, user_id: UUID, resource: str, offset: int) -> GrantList:
    rows = db.execute(
        select(OAuthGrant, OAuthClient.name, OAuthClient.disabled_at)
        .join(OAuthClient)
        .where(
            OAuthGrant.user_id == user_id,
            OAuthGrant.resource == resource,
            OAuthGrant.revoked_at.is_(None),
            OAuthGrant.expires_at > utcnow(),
        )
        .order_by(OAuthGrant.created_at.desc(), OAuthGrant.id.desc())
        .offset(offset)
        .limit(PAGE_SIZE + 1)
    ).all()
    items = [
        GrantSummary(
            id=g.id,
            client_id=g.client_id,
            client_name=name,
            resource=g.resource,
            scope=g.scope,
            created_at=g.created_at,
            expires_at=g.expires_at,
            client_enabled=disabled is None,
        )
        for g, name, disabled in rows[:PAGE_SIZE]
    ]
    return GrantList(
        user_id=user_id, items=items, next_offset=offset + PAGE_SIZE if len(rows) > PAGE_SIZE else None
    )


def revoke_locked(db: Session, grant: OAuthGrant) -> None:
    """Caller holds the grant lock, the same lock used for exchange and rotation."""
    if grant.revoked_at is not None:
        return
    now = utcnow()
    grant.revoked_at = now
    db.execute(
        update(OAuthRefreshToken)
        .where(OAuthRefreshToken.grant_id == grant.id, OAuthRefreshToken.revoked_at.is_(None))
        .values(revoked_at=now)
    )


def revoke_owned(db: Session, user_id: UUID, resource: str, grant_id: UUID) -> bool:
    grant = db.scalar(
        select(OAuthGrant)
        .where(
            OAuthGrant.id == grant_id,
            OAuthGrant.resource == resource,
            OAuthGrant.user_id == user_id,
        )
        .with_for_update()
    )
    if grant is None:
        return False
    revoke_locked(db, grant)
    return True


def load_access(db: Session, verifier: AccessVerifier, raw: str) -> AccessToken | None:
    claims = verifier.verify(raw)
    if claims is None:
        return None
    grant = db.scalar(
        select(OAuthGrant)
        .join(OAuthClient)
        .join(User, User.id == OAuthGrant.user_id)
        .where(
            OAuthGrant.id == claims.grant_id,
            OAuthGrant.user_id == claims.sub,
            OAuthGrant.client_id == claims.client_id,
            OAuthGrant.resource == verifier.resource,
            OAuthGrant.scope == claims.scope,
            OAuthGrant.revoked_at.is_(None),
            OAuthGrant.expires_at > utcnow(),
            OAuthClient.disabled_at.is_(None),
            OAuthClient.allowed_scope == claims.scope,
            User.is_active.is_(True),
        )
    )
    if grant is None:
        return None
    return AccessToken(
        token=raw,
        client_id=grant.client_id,
        scopes=[grant.scope],
        subject=str(grant.user_id),
        resource=grant.resource,
        expires_at=claims.exp,
        claims={"grant_id": str(grant.id)},
    )


def revoke_credential(db: Session, verifier: AccessVerifier, token: AccessToken | RefreshToken) -> None:
    query = select(OAuthGrant).where(
        OAuthGrant.client_id == token.client_id, OAuthGrant.resource == verifier.resource
    )
    if isinstance(token, AccessToken):
        claims = verifier.verify(token.token)
        if not claims:
            return
        query = query.where(OAuthGrant.id == claims.grant_id, OAuthGrant.user_id == claims.sub)
    else:
        query = query.join(OAuthRefreshToken).where(OAuthRefreshToken.token_hash == hash_token(token.token))
    grant = db.scalar(query.with_for_update(of=OAuthGrant))
    if grant:
        revoke_locked(db, grant)

"""Only trusted management commands may create OAuth clients."""

from datetime import timedelta
from uuid import UUID

from sqlalchemy import any_, select
from sqlalchemy.orm import Session

from apps.api.core.security import hash_token, verify_token_hash
from apps.api.db.base import utcnow
from apps.api.db.models import OAuthAuthorizationRequest, OAuthClient
from apps.api.schemas.oauth import ClientRegistration, PendingConsent

REQUEST_TTL = timedelta(minutes=5)


def register_client(db: Session, registration: ClientRegistration, secret: str) -> None:
    db.add(
        OAuthClient(
            client_id=registration.client_id,
            name=registration.name,
            secret_hash=hash_token(secret),
            redirect_uris=registration.redirect_uris,
            allowed_scope=registration.scope,
        )
    )
    db.flush()


def active_client(db: Session, client_id: str, *, secret: str | None = None) -> ClientRegistration | None:
    row = db.scalar(
        select(OAuthClient).where(
            OAuthClient.client_id == client_id,
            OAuthClient.disabled_at.is_(None),
        )
    )
    if row is None or (secret is not None and not verify_token_hash(row.secret_hash, secret)):
        return None
    return ClientRegistration(
        client_id=row.client_id, name=row.name, redirect_uris=row.redirect_uris, scope=row.allowed_scope
    )


def begin_request(
    db: Session,
    *,
    client_id: str,
    redirect_uri: str,
    resource: str,
    scope: str,
    challenge: str,
    state: str | None,
    binding: str,
) -> UUID:
    # Recheck the registration in the transaction that creates the pending request.
    client = db.scalar(
        select(OAuthClient)
        .where(
            OAuthClient.client_id == client_id,
            OAuthClient.disabled_at.is_(None),
        )
        .with_for_update()
    )
    if not client or redirect_uri not in client.redirect_uris or scope != client.allowed_scope:
        raise PermissionError
    row = OAuthAuthorizationRequest(
        client_id=client_id,
        redirect_uri=redirect_uri,
        resource=resource,
        scope=scope,
        code_challenge=challenge,
        state=state,
        browser_binding_hash=hash_token(binding),
        expires_at=utcnow() + REQUEST_TTL,
    )
    db.add(row)
    db.flush()
    return row.id


def pending_request(
    db: Session, request_id: UUID, binding: str, resource: str, *, lock: bool = False
) -> OAuthAuthorizationRequest | None:
    query = (
        select(OAuthAuthorizationRequest)
        .join(OAuthClient)
        .where(
            OAuthAuthorizationRequest.id == request_id,
            OAuthAuthorizationRequest.resource == resource,
            OAuthAuthorizationRequest.redirect_uri == any_(OAuthClient.redirect_uris),
            OAuthClient.allowed_scope == OAuthAuthorizationRequest.scope,
            OAuthAuthorizationRequest.decided_at.is_(None),
            OAuthAuthorizationRequest.expires_at > utcnow(),
            OAuthClient.disabled_at.is_(None),
        )
    )
    # Lock both rows until the decision commits. Recheck expiry after waiting for the lock.
    row = db.scalar(query.with_for_update() if lock else query)
    if not row or row.expires_at <= utcnow() or not verify_token_hash(row.browser_binding_hash, binding):
        return None
    return row


def pending_consent(db: Session, request_id: UUID, binding: str, resource: str) -> PendingConsent | None:
    row = pending_request(db, request_id, binding, resource)
    return PendingConsent(request_id=row.id, expires_at=row.expires_at) if row else None

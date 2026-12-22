"""Turn a browser-bound request into one decision inside the caller's transaction."""

from datetime import timedelta
from urllib.parse import urlencode
from uuid import UUID

from sqlalchemy.orm import Session

from apps.api.core.security import generate_token, hash_token
from apps.api.db.base import utcnow
from apps.api.db.models import OAuthAuthorizationCode, OAuthGrant
from apps.api.enums.oauth import ConsentDecision
from apps.api.schemas.access import UserProfile
from apps.api.schemas.oauth import ConsentDetails, ConsentResult, ConsentSubmission
from apps.api.services.oauth.clients import active_client, pending_request

CODE_TTL = timedelta(seconds=60)
GRANT_TTL = timedelta(days=30)


def describe_consent(
    db: Session, request_id: UUID, binding: str, resource: str, user: UserProfile
) -> ConsentDetails | None:
    row = pending_request(db, request_id, binding, resource)
    if not row:
        return None
    client = active_client(db, row.client_id)
    if not client or row.redirect_uri not in client.redirect_uris:
        return None
    return ConsentDetails(
        grant_days=GRANT_TTL.days,
        request_id=row.id,
        expires_at=row.expires_at,
        client_id=row.client_id,
        client_name=client.name,
        redirect_uri=row.redirect_uri,
        resource=row.resource,
        scope=client.scope,
        user_id=user.id,
        username=user.username,
    )


def decide_consent(
    db: Session, request_id: UUID, binding: str, resource: str, user: UserProfile, submission: ConsentSubmission
) -> ConsentResult | None:
    if user.id != submission.user_id:
        return None
    row = pending_request(db, request_id, binding, resource, lock=True)
    if not row:
        return None
    client = active_client(db, row.client_id)
    if not client:
        return None
    now = utcnow()
    if now >= row.expires_at:
        return None
    row.user_id = user.id
    row.decided_at = now
    if submission.decision == ConsentDecision.ALLOW:
        grant = OAuthGrant(
            client_id=row.client_id,
            user_id=user.id,
            resource=row.resource,
            scope=row.scope,
            expires_at=now + GRANT_TTL,
        )
        db.add(grant)
        db.flush()
        row.grant_id = grant.id
        db.flush()
        code = generate_token()
        db.add(OAuthAuthorizationCode(grant_id=grant.id, code_hash=hash_token(code), expires_at=now + CODE_TTL))
        params = {"code": code}
    else:
        params = {"error": "access_denied"}
    if row.state is not None:
        params["state"] = row.state
    # Preserve registered query parameters byte-for-byte.
    separator = "&" if "?" in row.redirect_uri else "?"
    return ConsentResult(redirect_uri=row.redirect_uri + separator + urlencode(params))

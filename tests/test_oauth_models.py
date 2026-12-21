"""PostgreSQL integration checks. Fixture changes roll back, including migration DDL."""

import os
from collections.abc import Iterator
from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import inspect, select
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from apps.api.core.security import generate_token, hash_token
from apps.api.db.base import Base, utcnow
from apps.api.db.migrations.versions import d103_oauth
from apps.api.db.models import (
    OAuthAuthorizationCode,
    OAuthAuthorizationRequest,
    OAuthClient,
    OAuthGrant,
    OAuthRefreshToken,
    SessionRecord,
    User,
)
from apps.api.db.session import get_engine
from apps.api.enums.access import ClientType

RESOURCE = "https://cedar.example.org/mcp"
CALLBACK = "https://client.example.org/callback"


@pytest.fixture
def db() -> Iterator[Session]:
    url = os.environ.get("CEDAR_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set CEDAR_TEST_DATABASE_URL to a dedicated migrated PostgreSQL test database")
    with get_engine(url).connect() as conn:
        with conn.begin() as transaction:
            with Session(bind=conn) as session:
                yield session
            transaction.rollback()


def _digest() -> str:
    return hash_token(generate_token())


def _user(db: Session) -> UUID:
    user = User(username=f"oauth-{uuid4()}", password_hash=_digest())
    db.add(user)
    db.flush()
    return user.id


def _client(db: Session) -> str:
    client = OAuthClient(
        client_id=str(uuid4()), name="Test client", secret_hash=_digest(), redirect_uris=[CALLBACK]
    )
    db.add(client)
    db.flush()
    return client.client_id


def _grant(db: Session) -> OAuthGrant:
    grant = OAuthGrant(
        client_id=_client(db), user_id=_user(db), resource=RESOURCE, expires_at=utcnow() + timedelta(days=30)
    )
    db.add(grant)
    db.flush()
    return grant


def _request(client_id: str) -> OAuthAuthorizationRequest:
    return OAuthAuthorizationRequest(
        client_id=client_id,
        resource=RESOURCE,
        redirect_uri=CALLBACK,
        browser_binding_hash=_digest(),
        code_challenge="a" * 43,
        expires_at=utcnow() + timedelta(minutes=5),
    )


def _reject(db: Session, row: Base) -> None:
    with pytest.raises(IntegrityError), db.begin_nested():
        db.add(row)
        db.flush()


def test_login_consent_and_code_are_separate(db: Session) -> None:
    grant = _grant(db)
    login = SessionRecord(
        user_id=grant.user_id,
        client_type=ClientType.WEB.value,
        token_hash=_digest(),
        expires_at=utcnow() + timedelta(hours=1),
    )
    request = _request(grant.client_id)
    db.add_all([request, login])
    db.flush()
    assert request.grant_id is request.user_id is request.decided_at is None
    expires = utcnow() + timedelta(minutes=1)
    _reject(db, OAuthAuthorizationCode(grant_id=grant.id, code_hash=_digest(), expires_at=expires))

    request.user_id = grant.user_id
    request.decided_at = utcnow()
    request.grant_id = grant.id
    db.flush()
    code = OAuthAuthorizationCode(grant_id=grant.id, code_hash=_digest(), expires_at=expires)
    db.add(code)
    db.flush()
    _reject(db, OAuthAuthorizationCode(grant_id=grant.id, code_hash=_digest(), expires_at=expires))
    code.consumed_at = utcnow()
    db.delete(login)
    db.flush()
    db.expire_all()
    assert code.consumed_at and grant.revoked_at is None

    denied = _request(grant.client_id)
    denied.user_id = grant.user_id
    db.add(denied)
    db.flush()
    denied.decided_at = utcnow()
    db.flush()
    assert denied.grant_id is None


def test_decision_binding_and_expiry(db: Session) -> None:
    grant = _grant(db)
    for mismatch in ("user", "client", "resource", "time", "anonymous", "pending"):
        request = _request(_client(db) if mismatch == "client" else grant.client_id)
        request.created_at = utcnow() - timedelta(seconds=1)
        request.grant_id = grant.id
        if mismatch != "anonymous":
            request.user_id = _user(db) if mismatch == "user" else grant.user_id
        if mismatch == "resource":
            request.resource = "https://other.example.org/mcp"
        if mismatch != "pending":
            request.decided_at = request.expires_at if mismatch == "time" else utcnow()
        _reject(db, request)


def test_client_and_request_constraints(db: Session) -> None:
    for redirects in ([], [""]):
        _reject(
            db, OAuthClient(client_id=str(uuid4()), name="Test", secret_hash=_digest(), redirect_uris=redirects)
        )
    client_id = _client(db)
    for field, value in (
        ("scope", "cedar.write"),
        ("code_challenge", "invalid"),
        ("browser_binding_hash", "invalid"),
    ):
        request = _request(client_id)
        setattr(request, field, value)
        _reject(db, request)


def test_rotation_is_linear_and_bound_to_grant(db: Session) -> None:
    first, other = _grant(db), _grant(db)
    expires = utcnow() + timedelta(days=1)

    def token(grant: OAuthGrant, previous_id: UUID | None = None) -> OAuthRefreshToken:
        return OAuthRefreshToken(
            grant_id=grant.id, previous_id=previous_id, token_hash=_digest(), expires_at=expires
        )

    root = token(first)
    db.add(root)
    db.flush()
    _reject(db, token(first, root.id))
    root.rotated_at = utcnow()
    db.flush()
    _reject(db, token(first))
    _reject(db, token(other, root.id))
    replacement = token(first, root.id)
    db.add(replacement)
    db.flush()
    replacement.revoked_at = utcnow()
    db.flush()
    _reject(db, token(first, root.id))
    duplicate = token(other)
    duplicate.token_hash = replacement.token_hash
    _reject(db, duplicate)


def test_oauth_migration_preserves_existing_login_and_blocks_data_loss(db: Session) -> None:
    conn = db.connection()
    tables = {
        model.__tablename__
        for model in (
            OAuthClient,
            OAuthGrant,
            OAuthAuthorizationRequest,
            OAuthAuthorizationCode,
            OAuthRefreshToken,
        )
    }
    login = SessionRecord(
        user_id=_user(db),
        client_type=ClientType.WEB.value,
        token_hash=_digest(),
        expires_at=utcnow() + timedelta(hours=1),
    )
    db.add(login)
    db.flush()
    login_query = select(SessionRecord.__table__).where(SessionRecord.id == login.id)
    before = conn.execute(login_query).one()
    with Operations.context(MigrationContext.configure(conn)):
        d103_oauth.downgrade()
        assert tables.isdisjoint(inspect(conn).get_table_names())
        d103_oauth.upgrade()
        assert tables.issubset(inspect(conn).get_table_names())
        assert conn.execute(login_query).one() == before
        client_id = _client(db)
        with pytest.raises(DBAPIError, match="OAuth client data exists"), conn.begin_nested():
            d103_oauth.downgrade()
        assert db.get(OAuthClient, client_id) is not None

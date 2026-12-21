"""Verify the complete local Web authorization, SDK token and refresh flow."""

import base64
import hashlib
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from datetime import timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from uuid import UUID

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from oauth_support import (
    CALLBACK,
    METADATA,
    ORIGIN,
    browser,
    login,
    params,
    register,
    web_headers,
)
from oauth_support import (
    registered_client as registered_client,
)
from oauth_support import (
    web_account as web_account,
)
from sqlalchemy import select, update

from apps.api.core.security import generate_token, hash_token
from apps.api.core.settings import MCPSettings, get_settings
from apps.api.db.base import utcnow
from apps.api.db.models import (
    OAuthAuthorizationCode,
    OAuthClient,
    OAuthGrant,
    OAuthRefreshToken,
    User,
)
from apps.api.db.session import get_session_factory
from apps.api.main import create_app
from apps.api.services.oauth.signing import TokenSigner

RESOURCE = ORIGIN + "/mcp"
type Form = dict[str, str]


@dataclass(repr=False)
class Flow:
    client: TestClient
    uid: str
    credentials: Form
    exchange: Form

    def refresh(self, token: str) -> Form:
        return self.credentials | {"grant_type": "refresh_token", "refresh_token": token}


@pytest.fixture
def flow(client_id: str, account: tuple[str, str], tmp_path: Path) -> Iterator[Flow]:
    with browser() as client:
        uid = login(client, account)
        verifier = generate_token()
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
        path = client.get("/authorize", params=params(client_id) | {"code_challenge": challenge}).headers[
            "location"
        ]
        decision = client.post(
            path + "/decision", headers=web_headers(client), json={"user_id": uid, "decision": "allow"}
        )
        code = parse_qs(urlsplit(decision.json()["redirect_uri"]).query)["code"][0]
        credentials = dict(
            client_id=client_id, client_secret=(tmp_path / "secret").read_text(), resource=RESOURCE
        )
        exchange = credentials | dict(
            grant_type="authorization_code", code=code, code_verifier=verifier, redirect_uri=CALLBACK
        )
        yield Flow(client, uid, credentials, exchange)


def test_signed_token_and_rotation(flow: Flow, client_id: str) -> None:
    metadata = flow.client.get(METADATA).json()
    assert metadata["grant_types_supported"] == ["authorization_code", "refresh_token"]
    key = flow.client.get(metadata["jwks_uri"]).json()["keys"][0]
    assert set(key) == {"kid", "kty", "alg", "use", "n", "e"}
    response = flow.client.post("/token", data=flow.exchange)
    assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
    pair = response.json()
    assert pair["token_type"] == "Bearer" and pair["expires_in"] == 900 and pair["scope"] == "cedar.read"
    token = pair["access_token"]
    header = jwt.get_unverified_header(token)
    assert header["typ"] == "at+jwt" and header["kid"] == key["kid"]
    claims = jwt.decode(
        token, jwt.PyJWK.from_dict(key), algorithms=["RS256"], issuer=metadata["issuer"], audience=RESOURCE
    )
    assert claims["sub"] == flow.uid and claims["client_id"] == client_id and claims["scope"] == "cedar.read"
    assert claims["exp"] - claims["iat"] == 900 and claims["jti"]
    assert flow.client.post("/mcp", headers={"Authorization": "Bearer " + token}).status_code == 401
    assert flow.client.post("/token", data=flow.exchange).json()["error"] == "invalid_grant"
    r1 = pair["refresh_token"]
    refresh = flow.refresh(r1)
    for bad in [dict(scope="write"), dict(resource=ORIGIN + "/other"), dict(resource="")]:
        assert flow.client.post("/token", data=refresh | bad).status_code == 400
    second = flow.client.post("/token", data=refresh | {"scope": "cedar.read"}).json()
    assert second["access_token"] != token and second["refresh_token"] != r1
    grant_id = UUID(claims["grant_id"])
    with get_session_factory()() as db:
        code = db.scalar(select(OAuthAuthorizationCode).filter_by(grant_id=grant_id))
        assert code and code.consumed_at
        old = db.scalar(select(OAuthRefreshToken).filter_by(token_hash=hash_token(r1)))
        assert old and old.rotated_at and not old.revoked_at
        new = db.scalar(select(OAuthRefreshToken).filter_by(previous_id=old.id))
        assert (
            new and new.token_hash == hash_token(second["refresh_token"]) and old.expires_at == new.expires_at
        )
    third = flow.client.post("/token", data=flow.refresh(second["refresh_token"])).json()
    assert flow.client.post("/token", data=refresh).json()["error"] == "invalid_grant"
    assert (
        flow.client.post("/token", data=flow.refresh(third["refresh_token"])).json()["error"] == "invalid_grant"
    )
    with get_session_factory()() as db:
        grant = db.get(OAuthGrant, grant_id)
        assert grant and grant.revoked_at
        assert all(row.revoked_at for row in db.scalars(select(OAuthRefreshToken).filter_by(grant_id=grant_id)))


def test_invalid_bindings_leave_code_unused(flow: Flow, client_id: str, tmp_path: Path) -> None:
    assert register(client_id + "-other", tmp_path / "other") == 0
    other = dict(client_id=client_id + "-other", client_secret=(tmp_path / "other").read_text())
    for bad in [
        dict(code_verifier=generate_token()),
        dict(code_verifier="x" * 42),
        dict(code_verifier="x" * 129),
        dict(code_verifier="!" * 43),
        dict(resource=ORIGIN),
        dict(redirect_uri=CALLBACK + "/"),
        dict(redirect_uri=CALLBACK.replace("client", "CLIENT")),
        other,
    ]:
        result = flow.client.post("/token", data=flow.exchange | bad)
        assert result.status_code == 400 and "access_token" not in result.json()
    for field in ["code_verifier", "redirect_uri", "resource", "code"]:
        data = {k: v for k, v in flow.exchange.items() if k != field}
        assert flow.client.post("/token", data=data).status_code == 400
    pair = flow.client.post("/token", data=flow.exchange).json()
    refresh = flow.refresh(pair["refresh_token"])
    assert flow.client.post("/token", data=refresh | other).status_code == 400
    assert flow.client.post("/token", data=refresh).status_code == 200


@pytest.mark.parametrize("refresh", [True, False])
def test_concurrent_token_use(flow: Flow, refresh: bool, client_id: str) -> None:
    data = flow.exchange
    if refresh:
        data = flow.refresh(flow.client.post("/token", data=data).json()["refresh_token"])

    def request_token(_: int) -> int:
        return flow.client.post("/token", data=data).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(request_token, range(2))) == [200, 400]
    with get_session_factory()() as db:
        grant = db.scalar(select(OAuthGrant).filter_by(client_id=client_id))
        assert grant and bool(grant.revoked_at) == refresh
        rows = db.scalars(select(OAuthRefreshToken).filter_by(grant_id=grant.id)).all()
        assert len(rows) == (2 if refresh else 1)


@pytest.mark.parametrize("target", ["code", "refresh", "grant", "user", "client", "revoked"])
def test_ineligible_credentials(flow: Flow, client_id: str, target: str) -> None:
    data = flow.exchange
    if target not in {"code", "user"}:
        data = flow.refresh(flow.client.post("/token", data=data).json()["refresh_token"])
    now = utcnow()
    with get_session_factory().begin() as db:
        grant = db.scalar(select(OAuthGrant).filter_by(client_id=client_id))
        assert grant
        if target in {"code", "refresh"}:
            model = OAuthAuthorizationCode if target == "code" else OAuthRefreshToken
            db.execute(
                update(model)
                .where(model.grant_id == grant.id)
                .values(created_at=now - timedelta(minutes=2), expires_at=now - timedelta(minutes=1))
            )
        elif target == "grant":
            grant.created_at = now - timedelta(minutes=2)
            grant.expires_at = now - timedelta(minutes=1)
        elif target == "user":
            db.execute(update(User).where(User.id == grant.user_id).values(is_active=False))
        elif target == "client":
            db.execute(update(OAuthClient).where(OAuthClient.client_id == client_id).values(disabled_at=now))
        else:
            grant.revoked_at = now
    assert flow.client.post("/token", data=data).status_code == (401 if target == "client" else 400)


@pytest.mark.parametrize("refresh", [True, False])
def test_signing_failure_rolls_back(flow: Flow, monkeypatch: pytest.MonkeyPatch, refresh: bool) -> None:
    data = flow.exchange
    if refresh:
        data = flow.refresh(flow.client.post("/token", data=data).json()["refresh_token"])

    def fail(self: TokenSigner, grant: OAuthGrant, issued: int, expires: int) -> str:
        raise RuntimeError("Unavailable signer")

    with monkeypatch.context() as patch:
        patch.setattr(TokenSigner, "sign", fail)
        with pytest.raises(RuntimeError, match="Unavailable signer"):
            flow.client.post("/token", data=data)
    assert flow.client.post("/token", data=data).status_code == 200


def test_persistent_signer(tmp_path: Path) -> None:
    keyfile = tmp_path / "signing.pem"
    settings = replace(
        get_settings(), mcp=MCPSettings(http_enabled=True, builtin_issuer=ORIGIN, signing_key_file=str(keyfile))
    )
    with pytest.raises(FileNotFoundError):
        create_app(settings)
    keyfile.write_bytes(
        rsa.generate_private_key(public_exponent=65537, key_size=2048).private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
        )
    )
    with TestClient(create_app(settings), base_url=ORIGIN, client=("127.0.0.1", 5001)) as first:
        kid = first.get("/oauth/jwks").json()["keys"][0]["kid"]
    with TestClient(create_app(settings), base_url=ORIGIN, client=("127.0.0.1", 5001)) as second:
        assert second.get("/oauth/jwks").json()["keys"][0]["kid"] == kid


def test_short_grant_caps_both_tokens(flow: Flow, client_id: str) -> None:
    until = utcnow() + timedelta(seconds=50)
    with get_session_factory().begin() as db:
        db.execute(update(OAuthGrant).where(OAuthGrant.client_id == client_id).values(expires_at=until))
    response = flow.client.post("/token", data=flow.exchange)
    assert 0 < response.json()["expires_in"] <= 50
    with get_session_factory()() as db:
        stored = db.scalar(
            select(OAuthRefreshToken).filter_by(token_hash=hash_token(response.json()["refresh_token"]))
        )
        assert stored and stored.expires_at == until


def test_invalid_grant_type_scope_and_duplicates(flow: Flow) -> None:
    for change, error in [
        (dict(grant_type="password"), "unsupported_grant_type"),
        (dict(scope="write"), "invalid_scope"),
        (dict(resource=[RESOURCE, RESOURCE]), "invalid_request"),
    ]:
        response = flow.client.post("/token", data=flow.exchange | change)
        assert response.status_code == 400 and response.json()["error"] == error
    assert flow.client.post("/token", data=flow.exchange).status_code == 200

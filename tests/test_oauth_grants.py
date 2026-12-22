"""Web ownership and OAuth client revocation use the same per-grant boundary."""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from mcp_oauth_support import ACCEPT, LIST
from oauth_support import (
    METADATA,
    ORIGIN,
    authorize,
    browser,
    login,
    register,
    web_headers,
)
from oauth_support import registered_client as registered_client
from oauth_support import web_account as web_account
from sqlalchemy import delete, update

from apps.api.core.security import generate_token, hash_password
from apps.api.db.base import utcnow
from apps.api.db.models import OAuthClient, OAuthGrant, User
from apps.api.db.session import get_session_factory

GRANTS = "/oauth/grants"


def tools(client: TestClient, token: str) -> int:
    return client.post("/mcp", headers=ACCEPT | {"Authorization": "Bearer " + token}, json=LIST).status_code


def refresh(client: TestClient, form: dict[str, str], raw: str) -> int:
    body = {k: form[k] for k in ("client_id", "client_secret", "resource")}
    return client.post("/token", data=body | dict(grant_type="refresh_token", refresh_token=raw)).status_code


def test_web_grant_ownership(client_id: str, account: tuple[str, str], tmp_path: Path) -> None:
    other_name = "second-" + client_id
    password = generate_token()
    with get_session_factory().begin() as db:
        db.add(User(username=other_name, password_hash=hash_password(password)))
    try:
        with browser() as client:
            assert client.get(GRANTS + "/list").status_code == 401
            uid = login(client, account)
            assert client.get("/api/auth/session").json()["oauth_grants_url"] == ORIGIN + GRANTS
            form = authorize(client, client_id, uid, tmp_path)
            first = client.post("/token", data=form).json()
            assert tools(client, first["access_token"]) == 200
            listing = client.get(GRANTS + "/list")
            assert listing.headers["cache-control"] == "no-store"
            assert "token" not in listing.text and "secret" not in listing.text
            item = listing.json()["items"][0]
            path = GRANTS + "/" + item["id"]
            assert item["client_id"] == client_id and item["client_enabled"]
            assert client.get(GRANTS + "/list?offset=-1").status_code == 400
            assert client.get(GRANTS + "/list?user_id=" + uid).status_code == 400
            assert client.delete(path, headers={"Origin": ORIGIN}).status_code == 403
            assert (
                client.delete(
                    path, headers=web_headers(client) | {"Origin": "https://other.example.org"}
                ).status_code
                == 403
            )
            assert (
                client.get(
                    GRANTS + "/list", headers={"Authorization": "Bearer " + first["access_token"]}
                ).status_code
                == 403
            )
            login(client, (other_name, password))
            assert client.get(GRANTS + "/list").json()["items"] == []
            assert client.delete(path, headers=web_headers(client)).status_code == 404
            assert tools(client, first["access_token"]) == 200
            login(client, account)
            second = client.post("/token", data=authorize(client, client_id, uid, tmp_path)).json()
            assert len(client.get(GRANTS + "/list").json()["items"]) == 2
            for _ in range(2):
                assert client.delete(path, headers=web_headers(client)).status_code == 204
            assert len(client.get(GRANTS + "/list").json()["items"]) == 1
            assert tools(client, first["access_token"]) == 401
            assert refresh(client, form, first["refresh_token"]) == 400
            assert client.post("/api/auth/logout", headers=web_headers(client)).status_code == 204
            assert tools(client, second["access_token"]) == 200
    finally:
        with get_session_factory().begin() as db:
            db.execute(delete(User).where(User.username == other_name))


@pytest.mark.parametrize("kind", ["access_token", "refresh_token"])
def test_client_revocation(client_id: str, account: tuple[str, str], tmp_path: Path, kind: str) -> None:
    assert register(client_id + "-other", tmp_path / "other") == 0
    with browser() as client:
        url = client.get(METADATA).json()["revocation_endpoint"]
        assert url == ORIGIN + "/revoke"
        form = authorize(client, client_id, login(client, account), tmp_path)
        pair = client.post("/token", data=form).json()
        data = dict(
            client_id=client_id, client_secret=form["client_secret"], token=pair[kind], token_type_hint=kind
        )
        assert client.post(url, data=data | dict(client_secret=generate_token())).status_code == 401
        assert client.post(url, data=data | dict(token="")).status_code == 400
        assert client.post(url, data=data | dict(token=generate_token())).status_code == 200
        assert (
            client.post(
                url,
                data=data
                | dict(client_id=client_id + "-other", client_secret=(tmp_path / "other").read_text()),
            ).status_code
            == 200
        )
        assert tools(client, pair["access_token"]) == 200
        for _ in range(2):
            result = client.post(url, data=data)
            assert result.status_code == 200 and result.content == b""
        assert tools(client, pair["access_token"]) == 401
        assert refresh(client, form, pair["refresh_token"]) == 400


@pytest.mark.parametrize("target", ["user", "client", "grant", "expiry"])
def test_live_access(client_id: str, account: tuple[str, str], tmp_path: Path, target: str) -> None:
    with browser() as client:
        uid = login(client, account)
        form = authorize(client, client_id, uid, tmp_path)
        pair = client.post("/token", data=form).json()
        assert tools(client, pair["access_token"]) == 200
        assert tools(client, pair["refresh_token"]) == 401
        assert tools(client, pair["access_token"] + "extra") == 401
        with get_session_factory().begin() as db:
            now = utcnow()
            if target == "client":
                db.execute(
                    update(OAuthClient).where(OAuthClient.client_id == client_id).values(disabled_at=now)
                )
            elif target == "user":
                db.execute(update(User).where(User.id == UUID(uid)).values(is_active=False))
            else:
                values = (
                    dict(revoked_at=now)
                    if target == "grant"
                    else dict(created_at=now - timedelta(minutes=2), expires_at=now - timedelta(minutes=1))
                )
                db.execute(update(OAuthGrant).where(OAuthGrant.client_id == client_id).values(**values))
        assert tools(client, pair["access_token"]) == 401


def test_revoke_during_refresh(client_id: str, account: tuple[str, str], tmp_path: Path) -> None:
    with browser() as client:
        form = authorize(client, client_id, login(client, account), tmp_path)
        pair = client.post("/token", data=form).json()
        path = GRANTS + "/" + client.get(GRANTS + "/list").json()["items"][0]["id"]
        with ThreadPoolExecutor(max_workers=2) as pool:
            pending = pool.submit(refresh, client, form, pair["refresh_token"])
            assert client.delete(path, headers=web_headers(client)).status_code == 204
            assert pending.result() in (200, 400)
        assert client.get(GRANTS + "/list").json()["items"] == []
        assert tools(client, pair["access_token"]) == 401
        assert refresh(client, form, pair["refresh_token"]) == 400


def test_page_boundaries_and_pending_code_revocation(
    client_id: str, account: tuple[str, str], tmp_path: Path
) -> None:
    with browser() as client:
        uid = login(client, account)
        form = authorize(client, client_id, uid, tmp_path)
        grant = client.get(GRANTS + "/list").json()["items"][0]
        assert client.delete(GRANTS + "/" + grant["id"], headers=web_headers(client)).status_code == 204
        assert client.post("/token", data=form).json()["error"] == "invalid_grant"
        with get_session_factory().begin() as db:
            for _ in range(21):
                db.add(
                    OAuthGrant(
                        user_id=UUID(uid),
                        client_id=client_id,
                        resource=ORIGIN + "/mcp",
                        expires_at=utcnow() + timedelta(hours=1),
                    )
                )
        first = client.get(GRANTS + "/list").json()
        assert len(first["items"]) == 20 and first["next_offset"] == 20
        last = client.get(GRANTS + "/list?offset=20").json()
        assert len(last["items"]) == 1 and last["next_offset"] is None
        assert last["items"][0] not in first["items"]


def test_builtin_claims_must_match_current_grant(
    client_id: str, account: tuple[str, str], tmp_path: Path
) -> None:
    from dataclasses import replace
    from time import time
    from uuid import uuid4

    import jwt
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    from apps.api.core.settings import MCPSettings, get_settings
    from apps.api.main import create_app

    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    filename = tmp_path / "test.pem"
    filename.write_bytes(
        private.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
        )
    )
    settings = replace(
        get_settings(),
        mcp=MCPSettings(http_enabled=True, builtin_issuer=ORIGIN, signing_key_file=str(filename)),
    )
    with TestClient(
        create_app(settings), base_url=ORIGIN, client=("127.0.0.1", 5001), follow_redirects=False
    ) as client:
        uid = login(client, account)
        form = authorize(client, client_id, uid, tmp_path)
        pair = client.post("/token", data=form).json()
        key = client.get("/oauth/jwks").json()["keys"][0]
        claims = jwt.decode(
            pair["access_token"], private.public_key(), algorithms=["RS256"], audience=ORIGIN + "/mcp"
        )
        assert tools(client, pair["access_token"]) == 200
        for change in [
            dict(sub=str(uuid4())),
            dict(client_id="another"),
            dict(grant_id=str(uuid4())),
            dict(exp=int(time()) - 1),
            dict(iat=int(time()) + 3600),
            dict(scope="write"),
            dict(iss="https://other.example.org"),
            dict(aud=ORIGIN + "/other"),
            dict(jti=None),
        ]:
            raw = jwt.encode(
                claims | change, private, algorithm="RS256", headers={"typ": "at+jwt", "kid": key["kid"]}
            )
            assert tools(client, raw) == 401
        for header in [{"typ": "JWT", "kid": key["kid"]}, {"typ": "at+jwt", "kid": "obsolete"}]:
            assert tools(client, jwt.encode(claims, private, algorithm="RS256", headers=header)) == 401


def test_local_oauth_tool_selection(
    client_id: str, account: tuple[str, str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import json

    from apps.api.core.settings import AppSettings
    from apps.api.main import create_app

    names = ["inspect_attempt", "list_workspaces", "list_workflow_tasks", "summarize_report",
             "trace_version", "compare_runs"]
    monkeypatch.setenv("CEDAR_MCP_HTTP_ENABLED", "true")
    monkeypatch.setenv("CEDAR_OAUTH_ISSUER", ORIGIN)
    monkeypatch.setenv("CEDAR_MCP_OAUTH_TOOLS", ", ".join(names))
    with TestClient(create_app(AppSettings.from_env()), base_url=ORIGIN, client=("127.0.0.1", 5001),
                    follow_redirects=False) as client:
        assert client.post("/mcp", headers=ACCEPT, json=LIST).status_code == 401
        form = authorize(client, client_id, login(client, account), tmp_path)
        headers = ACCEPT | {"Authorization": "Bearer " + client.post("/token", data=form).json()["access_token"]}
        listing = client.post("/mcp", headers=headers, json=LIST)
        payload = json.loads(next(line[6:] for line in listing.text.splitlines() if line.startswith("data: ")))
        assert [tool["name"] for tool in payload["result"]["tools"]] == names
        call = LIST | {"method": "tools/call", "params": {"name": "list_workspaces", "arguments": {}}}
        result = client.post("/mcp", headers=headers, json=call)
        assert '"items":[]' in result.text
        grant = client.get(GRANTS + "/list").json()["items"][0]["id"]
        assert client.delete(GRANTS + "/" + grant, headers=web_headers(client)).status_code == 204
        assert client.post("/mcp", headers=headers, json=call).status_code == 401

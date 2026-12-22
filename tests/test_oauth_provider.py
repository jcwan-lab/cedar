"""Run against an isolated PostgreSQL database migrated to d103_oauth."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from uuid import UUID, uuid4

import pytest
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
from pydantic import ValidationError
from sqlalchemy import select, update

from apps.api.core.security import generate_token, hash_token
from apps.api.core.settings import MCPSettings, get_settings
from apps.api.db.base import utcnow
from apps.api.db.models import (
    OAuthAuthorizationCode,
    OAuthAuthorizationRequest,
    OAuthClient,
    OAuthGrant,
)
from apps.api.db.session import get_session_factory
from apps.api.main import create_app
from apps.api.schemas.oauth import ClientRegistration, LocalIssuer


@pytest.mark.parametrize(
    "uris",
    [
        [],
        [CALLBACK, CALLBACK],
        ["http://client.example.org/cb"],
        [CALLBACK + "#frag"],
        ["https://*.example.org/cb"],
        ["https://user@client.example.org/cb"],
        [" " + CALLBACK],
    ],
)
def test_redirect_contract(uris: list[str]) -> None:
    with pytest.raises(ValidationError):
        ClientRegistration(client_id="local", name="Host", redirect_uris=uris)


def test_registration_contract() -> None:
    valid = dict(name="Host", client_id="local", redirect_uris=["http://localhost:8001/cb", CALLBACK])
    for bad in [
        valid | {"scope": "write"},
        valid | {"extra": True},
        valid | {"name": " "},
        valid | {"client_id": "a b"},
        {},
    ]:
        with pytest.raises(ValidationError):
            ClientRegistration.model_validate(bad)
    assert ClientRegistration.model_validate(valid).scope == "cedar.read"
    for origin in ["https://example.org", ORIGIN + "/", ORIGIN + "/other", ORIGIN + "?x"]:
        with pytest.raises(ValidationError):
            LocalIssuer(origin=origin)


def test_modes_and_discovery() -> None:
    for config in [MCPSettings(builtin_issuer=ORIGIN), MCPSettings(True, "external", ORIGIN)]:
        with pytest.raises(ValueError):
            create_app(replace(get_settings(), mcp=config))
    with TestClient(create_app(replace(get_settings(), mcp=MCPSettings()))) as client:
        assert client.get(METADATA).status_code == 404
    with browser() as client:
        challenge = client.post("/mcp")
        assert challenge.status_code == 401
        path = "/.well-known/oauth-protected-resource/mcp"
        assert ORIGIN + path in challenge.headers["www-authenticate"]
        metadata = client.get(METADATA).json()
        assert client.get(path).json()["authorization_servers"] == [metadata["issuer"]]
        assert metadata["code_challenge_methods_supported"] == ["S256"]
        assert metadata["token_endpoint_auth_methods_supported"] == ["client_secret_post"]
        assert not metadata.get("registration_endpoint")
        assert client.post("/register").status_code == 404
        assert client.post("/mcp", headers={"Authorization": "Bearer " + generate_token()}).status_code == 401
        assert client.get(METADATA, headers={"Host": "localhost:8000"}).status_code == 421
        assert client.get("/authorize", headers={"X-Forwarded-For": "127.0.0.1"}).status_code == 403
    with browser("192.0.2.1") as client:
        assert client.get(METADATA).status_code == client.post("/token").status_code == 403


def test_registration_and_token_boundary(
    client_id: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "secret"
    secret = path.read_text()
    assert path.stat().st_mode & 0o777 == 0o600
    assert register(client_id, tmp_path / "other") == 1
    assert not (tmp_path / "other").exists()
    assert register(client_id + "-other", path) == 1
    assert path.read_text() == secret
    assert secret not in "".join(capsys.readouterr())
    with get_session_factory()() as db:
        assert db.get(OAuthClient, client_id + "-other") is None
        registered = db.get(OAuthClient, client_id)
        assert registered and registered.secret_hash == hash_token(secret)
    data = dict(
        client_id=client_id,
        client_secret=secret,
        grant_type="authorization_code",
        code=generate_token(),
        redirect_uri=CALLBACK,
        code_verifier=generate_token(),
        resource=ORIGIN + "/mcp",
    )
    with browser() as client:
        assert client.post("/token", data=data | {"client_secret": generate_token()}).status_code == 401
        assert client.post("/token", data=data | {"client_secret": ""}).status_code == 401
        assert client.post("/token", data=data, headers={"Authorization": "Basic invalid"}).status_code == 401
        response = client.post("/token", data=data)
        assert response.status_code == 400 and response.json()["error"] == "invalid_grant"
        assert secret not in response.text and "access_token" not in response.json()
        with get_session_factory().begin() as db:
            db.execute(
                update(OAuthClient).where(OAuthClient.client_id == client_id).values(disabled_at=utcnow())
            )
        assert client.post("/token", data=data).status_code == 401


def test_pending_request(client_id: str) -> None:
    query = params(client_id)
    with browser() as client:
        result = client.get("/authorize", params=query)
        assert result.status_code == 302
        path = result.headers["location"]
        assert path.startswith("/oauth/consent/")
        assert "HttpOnly" in result.headers["set-cookie"] and "Max-Age=300" in result.headers["set-cookie"]
        request_id = UUID(path.split("/")[-1])
        with get_session_factory()() as db:
            row = db.get(OAuthAuthorizationRequest, request_id)
            assert row and row.state == query["state"] and row.code_challenge == query["code_challenge"]
            assert row.grant_id is row.user_id is row.decided_at is None
            assert row.browser_binding_hash == hash_token(result.cookies["cedar_oauth_binding"])
        pending = client.get(path)
        assert pending.json()["status"] == "pending" and pending.headers["cache-control"] == "no-store"
        assert (
            client.get(path, headers={"Cookie": "cedar_oauth_binding=" + generate_token()}).status_code == 404
        )
        with get_session_factory().begin() as db:
            db.execute(
                update(OAuthAuthorizationRequest)
                .where(OAuthAuthorizationRequest.id == request_id)
                .values(created_at=utcnow() - timedelta(minutes=6), expires_at=utcnow() - timedelta(minutes=1))
            )
        assert client.get(path).status_code == 404


def test_invalid_authorizations(client_id: str) -> None:
    query = params(client_id)
    with browser() as client:
        assert client.head("/authorize", params=query).status_code == 405
        assert client.get("/authorize", params=[*query.items(), ("scope", "cedar.read")]).status_code == 400
        for key in [
            "redirect_uri",
            "code_challenge_method",
            "code_challenge",
            "resource",
            "scope",
            "client_id",
        ]:
            response = client.get("/authorize", params={k: v for k, v in query.items() if k != key})
            assert response.status_code == 400 or response.headers["location"].startswith(CALLBACK + "?error=")
        for change in [
            dict(client_id=str(uuid4())),
            dict(redirect_uri=CALLBACK + "/"),
            dict(redirect_uri=CALLBACK.replace("client", "CLIENT")),
            dict(code_challenge_method="plain"),
        ]:
            response = client.get("/authorize", params=query | change)
            assert response.status_code == 400 and "location" not in response.headers
        for change in [dict(scope="write"), dict(resource=ORIGIN + "/wrong"), dict(code_challenge="short")]:
            response = client.get("/authorize", params=query | change)
            assert response.headers["location"].startswith(CALLBACK + "?error=")
        with get_session_factory().begin() as db:
            assert db.scalar(select(OAuthAuthorizationRequest).filter_by(client_id=client_id)) is None
            db.execute(
                update(OAuthClient).where(OAuthClient.client_id == client_id).values(disabled_at=utcnow())
            )
        assert client.get("/authorize", params=query).status_code == 400


def test_pending_is_scoped_to_browser_resource_and_registration(client_id: str) -> None:
    with browser() as client:
        paths = [client.get("/authorize", params=params(client_id)).headers["location"] for _ in range(2)]
        assert paths[0] != paths[1]
        assert all(client.get(path).status_code == 200 for path in paths)
        with get_session_factory().begin() as db:
            db.execute(
                update(OAuthAuthorizationRequest)
                .where(OAuthAuthorizationRequest.id == UUID(paths[0].split("/")[-1]))
                .values(resource="http://localhost:8000/mcp")
            )
        assert client.get(paths[0]).status_code == 404
        assert client.get(paths[1]).status_code == 200
        with get_session_factory().begin() as db:
            db.execute(
                update(OAuthClient)
                .where(OAuthClient.client_id == client_id)
                .values(redirect_uris=[CALLBACK + "/new"])
            )
        assert client.get(paths[1]).status_code == 404


@pytest.mark.parametrize("decision", ["allow", "deny"])
def test_web_consent(
    client_id: str, account: tuple[str, str], decision: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from apps.api.routers.oauth import consent

    monkeypatch.setattr(consent, "DIST", tmp_path)
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<html>CEDAR</html>")
    with browser() as client:
        query = params(client_id) | {"state": "opaque+/=&中文"}
        path = client.get("/authorize", params=query).headers["location"]
        page = client.get(path, headers={"Accept": "text/html"})
        assert page.text == "<html>CEDAR</html>"
        assert "frame-ancestors 'none'" in page.headers["content-security-policy"]
        assert client.get(path + "/details").status_code == 401
        uid = login(client, account)
        details = client.get(path + "/details").json()
        assert details["username"] == account[0] and details["client_name"] == "Local Host"
        assert details["scope"] == "cedar.read" and details["resource"] == ORIGIN + "/mcp"
        assert "code_challenge" not in details and "state" not in details
        payload = {"user_id": uid, "decision": decision}
        binding = client.cookies["cedar_oauth_binding"]
        response = client.post(path + "/decision", json=payload, headers=web_headers(client))
        assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
        callback = response.json()["redirect_uri"]
        assert callback.startswith(CALLBACK + "?")
        result = parse_qs(urlsplit(callback).query)
        assert result["state"] == [query["state"]]
        assert "cedar_oauth_binding" not in client.cookies
        client.cookies.set("cedar_oauth_binding", binding)
        assert client.post(path + "/decision", json=payload, headers=web_headers(client)).status_code == 404
        assert client.get(path + "/details").status_code == 404
        with get_session_factory()() as db:
            row = db.get(OAuthAuthorizationRequest, UUID(details["request_id"]))
            assert row and str(row.user_id) == uid and row.decided_at
            grant = db.scalar(select(OAuthGrant).filter_by(client_id=client_id))
            if decision == "deny":
                assert result == {"error": ["access_denied"], "state": [query["state"]]}
                assert grant is None and row.grant_id is None
            else:
                assert grant and grant.id == row.grant_id and grant.user_id == row.user_id
                code = db.scalar(select(OAuthAuthorizationCode).filter_by(grant_id=grant.id))
                assert code and code.code_hash == hash_token(result["code"][0])
                assert code.consumed_at is None and code.expires_at < grant.expires_at
                assert "access_token" not in result


@pytest.mark.parametrize("decision", ["allow", "deny"])
def test_consent_rechecks_registered_callback_on_submit(
    client_id: str, account: tuple[str, str], decision: str
) -> None:
    with browser() as client:
        uid = login(client, account)
        path = client.get("/authorize", params=params(client_id)).headers["location"]
        details = client.get(path + "/details").json()
        with get_session_factory().begin() as db:
            db.execute(
                update(OAuthClient)
                .where(OAuthClient.client_id == client_id)
                .values(redirect_uris=[CALLBACK + "/new"])
            )
        response = client.post(
            path + "/decision", json={"user_id": uid, "decision": decision}, headers=web_headers(client)
        )
        assert response.status_code == 404 and not response.content and "location" not in response.headers
        with get_session_factory()() as db:
            row = db.get(OAuthAuthorizationRequest, UUID(details["request_id"]))
            assert row and row.decided_at is None and row.grant_id is None
            assert db.scalar(select(OAuthGrant).filter_by(client_id=client_id)) is None


def test_consent_rejects_invalid_decisions(client_id: str, account: tuple[str, str]) -> None:
    with browser() as client:
        uid = login(client, account)
        path = client.get("/authorize", params=params(client_id)).headers["location"]
        url = path + "/decision"
        payload = {"decision": "allow", "user_id": uid}
        headers = web_headers(client)
        for body in [
            {},
            {"decision": "allow"},
            payload | {"redirect_uri": "https://other.example.org/"},
            payload | {"decision": "yes"},
        ]:
            assert client.post(url, headers=headers, json=body).status_code == 400
        for wrong in [
            {"Origin": ORIGIN},
            {"X-CSRF-Token": generate_token(), "Origin": ORIGIN},
            headers | {"Origin": "https://other.example.org"},
            headers | {"Authorization": "Bearer " + generate_token()},
        ]:
            assert client.post(url, headers=wrong, json=payload).status_code == 403
        assert client.post(url, headers=headers, json=payload | {"user_id": str(uuid4())}).status_code == 404
        assert (
            client.post(
                url,
                headers=headers | {"Cookie": "cedar_session=" + client.cookies["cedar_session"]},
                json=payload,
            ).status_code
            == 404
        )
        assert client.get(path + "/details").status_code == 200
        assert client.post("/api/auth/logout", headers=headers).status_code == 204
        assert client.post(url, headers=headers, json=payload).status_code == 401
        login(client, account)
        with get_session_factory().begin() as db:
            db.execute(
                update(OAuthClient).where(OAuthClient.client_id == client_id).values(disabled_at=utcnow())
            )
        assert client.post(url, headers=web_headers(client), json=payload).status_code == 404
        with get_session_factory()() as db:
            row = db.scalar(select(OAuthAuthorizationRequest).filter_by(client_id=client_id))
            assert row and row.decided_at is None and row.grant_id is None


def test_concurrent_decisions(client_id: str, account: tuple[str, str]) -> None:
    with browser() as client:
        uid = login(client, account)
        path = client.get("/authorize", params=params(client_id)).headers["location"]
        headers = web_headers(client) | {"Cookie": "; ".join(f"{k}={v}" for k, v in client.cookies.items())}

        def submit(decision: str) -> int:
            return client.post(
                path + "/decision", headers=headers, json={"user_id": uid, "decision": decision}
            ).status_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            assert sorted(pool.map(submit, ["allow", "deny"])) == [200, 404]
        with get_session_factory()() as db:
            row = db.scalar(select(OAuthAuthorizationRequest).filter_by(client_id=client_id))
            assert row and row.decided_at
            grants = db.scalars(select(OAuthGrant).filter_by(client_id=client_id)).all()
            assert [g.id for g in grants] == ([row.grant_id] if row.grant_id else [])


def test_code_failure_rolls_back_decision(
    client_id: str, account: tuple[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    from apps.api.services.oauth import consent

    def unavailable() -> str:
        raise RuntimeError("Code issuance unavailable")

    with browser() as client:
        uid = login(client, account)
        path = client.get("/authorize", params=params(client_id)).headers["location"]
        monkeypatch.setattr(consent, "generate_token", unavailable)
        with pytest.raises(RuntimeError, match="Code issuance unavailable"):
            client.post(
                path + "/decision", headers=web_headers(client), json={"decision": "allow", "user_id": uid}
            )
        assert client.get(path + "/details").status_code == 200
        with get_session_factory()() as db:
            assert db.scalar(select(OAuthGrant).filter_by(client_id=client_id)) is None


def test_consent_expired_after_render(client_id: str, account: tuple[str, str]) -> None:
    with browser() as client:
        uid = login(client, account)
        path = client.get("/authorize", params=params(client_id)).headers["location"]
        assert client.get(path + "/details").status_code == 200
        with get_session_factory().begin() as db:
            db.execute(
                update(OAuthAuthorizationRequest)
                .where(OAuthAuthorizationRequest.client_id == client_id)
                .values(created_at=utcnow() - timedelta(minutes=6), expires_at=utcnow() - timedelta(minutes=1))
            )
        assert (
            client.post(
                path + "/decision", headers=web_headers(client), json={"decision": "allow", "user_id": uid}
            ).status_code
            == 404
        )
        with get_session_factory()() as db:
            assert db.scalar(select(OAuthGrant).filter_by(client_id=client_id)) is None


def test_reserved_response_fields_rejected() -> None:
    for field in ("code", "state", "error", "%63ode"):
        with pytest.raises(ValidationError):
            ClientRegistration(client_id="host", name="host", redirect_uris=[CALLBACK + "?" + field + "=value"])

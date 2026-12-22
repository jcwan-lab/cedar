"""Run against an isolated PostgreSQL database migrated to d103_oauth."""

import base64
import hashlib
import os
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete

from apps.api.cmd.__main__ import main
from apps.api.core.security import generate_token, hash_password
from apps.api.core.settings import MCPSettings, clear_settings_cache, get_settings
from apps.api.db.models import (
    OAuthAuthorizationRequest,
    OAuthClient,
    OAuthGrant,
    User,
)
from apps.api.db.session import get_session_factory
from apps.api.main import create_app

ORIGIN = "http://127.0.0.1:8000"
CALLBACK = "https://client.example.org/callback"
METADATA = "/.well-known/oauth-authorization-server"


def browser(host: str = "127.0.0.1") -> TestClient:
    settings = replace(get_settings(), mcp=MCPSettings(http_enabled=True, builtin_issuer=ORIGIN))
    return TestClient(create_app(settings), base_url=ORIGIN, client=(host, 5001), follow_redirects=False)


def register(client_id: str, path: Path) -> int:
    return main(
        [
            "register-oauth-client",
            "--client-id",
            client_id,
            "--name",
            "Local Host",
            "--redirect-uri",
            CALLBACK,
            "--secret-file",
            str(path),
        ]
    )


@pytest.fixture(name="client_id")
def registered_client(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[str]:
    url = os.getenv("CEDAR_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set CEDAR_TEST_DATABASE_URL to an isolated PostgreSQL database")
    monkeypatch.setenv("CEDAR_DATABASE_URL", url)
    clear_settings_cache()
    identifier = str(uuid4())
    try:
        assert register(identifier, tmp_path / "secret") == 0
        yield identifier
    finally:
        with get_session_factory(url).begin() as db:
            db.execute(
                delete(OAuthAuthorizationRequest).where(OAuthAuthorizationRequest.client_id == identifier)
            )
            db.execute(delete(OAuthGrant).where(OAuthGrant.client_id.in_([identifier, identifier + "-other"])))
            db.execute(
                delete(OAuthClient).where(OAuthClient.client_id.in_([identifier, identifier + "-other"]))
            )
        clear_settings_cache()


def params(client_id: str) -> dict[str, str]:
    return dict(
        client_id=client_id,
        redirect_uri=CALLBACK,
        resource=ORIGIN + "/mcp",
        scope="cedar.read",
        state="client-state",
        response_type="code",
        code_challenge=generate_token(),
        code_challenge_method="S256",
    )


@pytest.fixture(name="account")
def web_account(client_id: str) -> Iterator[tuple[str, str]]:
    password = generate_token()
    username = "user-" + client_id
    with get_session_factory().begin() as db:
        db.add(User(username=username, password_hash=hash_password(password)))
    try:
        yield username, password
    finally:
        with get_session_factory().begin() as db:
            db.execute(delete(User).where(User.username == username))


def login(client: TestClient, account: tuple[str, str]) -> str:
    username, password = account
    result = client.post("/api/auth/login", json={"username": username, "password": password})
    assert result.status_code == 200
    return result.json()["user"]["id"]


def web_headers(client: TestClient) -> dict[str, str]:
    return {"Origin": ORIGIN, "X-CSRF-Token": client.cookies["cedar_csrf"]}


def authorize(client: TestClient, client_id: str, uid: str, tmp_path: Path) -> dict[str, str]:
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
        client_id=client_id, client_secret=(tmp_path / "secret").read_text(), resource=ORIGIN + "/mcp"
    )
    exchange = credentials | dict(
        grant_type="authorization_code", code=code, code_verifier=verifier, redirect_uri=CALLBACK
    )
    return exchange

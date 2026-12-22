"""Exercise two real PostgreSQL databases, including colliding user IDs."""

import os
from collections.abc import Iterator
from dataclasses import dataclass, replace
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from mcp_oauth_support import ACCEPT, BASE, LIST, LOCAL, LocalIssuer
from oauth_support import ORIGIN, authorize, login
from oauth_support import registered_client as registered_client
from oauth_support import web_account as web_account
from sqlalchemy import delete, select

from apps.api.core.security import hash_password
from apps.api.core.settings import AppSettings, MCPSettings, clear_settings_cache, get_settings
from apps.api.db.models.access import User, Workspace, WorkspaceMember
from apps.api.db.session import get_session_factory
from apps.api.main import create_app


@dataclass(frozen=True)
class DatabasePair:
    configured: AppSettings
    user_id: UUID
    target: UUID
    other: UUID


@pytest.fixture
def databases(account: tuple[str, str], monkeypatch: pytest.MonkeyPatch) -> Iterator[DatabasePair]:
    other_url = os.getenv("CEDAR_TEST_OTHER_DATABASE_URL")
    if not other_url:
        pytest.skip("Run ./dev/test.sh to create two isolated databases")
    configured = get_settings()
    url = configured.database.url
    assert url != other_url
    target, other = uuid4(), uuid4()
    with get_session_factory(url)() as db:
        uid = db.scalar(select(User.id).where(User.username == account[0]))
        assert uid is not None
    try:
        for database, workspace_id in ((url, target), (other_url, other)):
            with get_session_factory(database).begin() as db:
                if database == other_url:
                    db.add(User(id=uid, username=account[0], password_hash=hash_password(account[1])))
                db.add(Workspace(id=workspace_id, name=str(workspace_id), slug=str(workspace_id)))
                db.flush()
                db.add(WorkspaceMember(workspace_id=workspace_id, user_id=uid, is_workspace_admin=True))
        monkeypatch.setenv("CEDAR_DATABASE_URL", other_url)
        clear_settings_cache()
        assert get_settings().database.url == other_url
        yield DatabasePair(configured, uid, target, other)
    finally:
        monkeypatch.setenv("CEDAR_DATABASE_URL", url)
        clear_settings_cache()
        for database, workspace_id in ((url, target), (other_url, other)):
            with get_session_factory(database).begin() as db:
                db.execute(delete(Workspace).where(Workspace.id == workspace_id))
                if database == other_url:
                    db.execute(delete(User).where(User.id == uid))


def test_default_sessions_follow_current_configuration(databases: DatabasePair) -> None:
    # The account fixture opened the original default pool before the environment changed.
    with get_session_factory()() as db:
        assert db.get(Workspace, databases.other) is not None
        assert db.get(Workspace, databases.target) is None


def test_builtin_oauth_and_tools_use_application_database(
    databases: DatabasePair, account: tuple[str, str], client_id: str, tmp_path: Path
) -> None:
    mcp = MCPSettings(http_enabled=True, builtin_issuer=ORIGIN, oauth_tools=("list_workspaces",))
    application = create_app(replace(databases.configured, mcp=mcp))
    with TestClient(application, base_url=ORIGIN, client=LOCAL, follow_redirects=False) as client:
        uid = login(client, account)
        form = authorize(client, client_id, uid, tmp_path)
        token = client.post("/token", data=form).json()["access_token"]
        call = LIST | {"method": "tools/call", "params": {"name": "list_workspaces", "arguments": {}}}
        result = client.post("/mcp", headers=ACCEPT | {"Authorization": f"Bearer {token}"}, json=call)
        assert result.status_code == 200
        assert str(databases.target) in result.text and str(databases.other) not in result.text


def test_cli_session_cannot_cross_applications(databases: DatabasePair, account: tuple[str, str]) -> None:
    mcp = MCPSettings(http_enabled=True)
    custom = create_app(replace(databases.configured, mcp=mcp))
    default = create_app(replace(get_settings(), mcp=mcp))
    with (
        TestClient(custom, base_url=BASE, client=LOCAL) as first,
        TestClient(default, base_url=BASE, client=LOCAL) as second,
    ):
        for client, peer, expected in ((first, second, databases.target), (second, first, databases.other)):
            response = client.post("/api/auth/login", json={
                "username": account[0], "password": account[1], "client_type": "cli",
            }).json()
            assert [row["id"] for row in response["workspaces"]] == [str(expected)]
            headers = ACCEPT | {"Authorization": "Bearer " + response["access_token"]}
            own_status = client.post("/mcp", headers=headers, json=LIST).status_code
            peer_status = peer.post("/mcp", headers=headers, json=LIST).status_code
            assert (own_status, peer_status) == (200, 401)
            with client.websocket_connect(f"/api/workspaces/{expected}/jobs/ws", headers=headers) as socket:
                assert socket.receive_json() == {"type": "jobs_snapshot", "jobs": []}


def test_external_oauth_checks_application_user(
    databases: DatabasePair, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    issuer = LocalIssuer(tmp_path / "issuer.json", monkeypatch, {"user": databases.user_id})
    with get_session_factory(get_settings().database.url).begin() as db:
        db.get_one(User, databases.user_id).is_active = False
    for settings, status in ((databases.configured, 200), (get_settings(), 403)):
        application = create_app(replace(settings, mcp=issuer.settings))
        with TestClient(application, base_url=BASE, client=LOCAL) as client:
            actual = client.post("/mcp", headers=issuer.headers("user"), json=LIST).status_code
            assert actual == status

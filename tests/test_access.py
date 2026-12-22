from collections.abc import Generator
import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from apps.api.core.errors import AccessError
from apps.api.core.security import login_rate_limiter
from apps.api.core.settings import clear_settings_cache
from apps.api.db.session import get_engine, get_session_factory
from apps.api.main import create_app
from apps.api.services.access import bootstrap_platform_admin

TEST_DATABASE_URL = os.environ.get(
    "CEDAR_TEST_DATABASE_URL",
    "postgresql+psycopg://cedar:cedar_dev_password@127.0.0.1:5432/cedar_test",
)


@pytest.fixture(autouse=True)
def clean_test_db(monkeypatch: pytest.MonkeyPatch) -> Generator[None, None, None]:
    monkeypatch.setenv("CEDAR_DATABASE_URL", TEST_DATABASE_URL)
    clear_settings_cache()
    get_engine.cache_clear()
    login_rate_limiter.clear_all()

    engine = get_engine(TEST_DATABASE_URL)
    with engine.begin() as conn:
        conn.execute(
            text(
                "TRUNCATE TABLE access_audit_logs, sessions, workspace_module_grants, "
                "workspace_members, workspaces, users RESTART IDENTITY CASCADE"
            )
        )
    yield
    login_rate_limiter.clear_all()


def _bootstrap_admin(username: str = "admin", password: str = "AdminPass123!") -> str:
    session = get_session_factory(TEST_DATABASE_URL)()
    try:
        profile = bootstrap_platform_admin(session, username=username, password=password)
        return str(profile.id)
    finally:
        session.close()


def test_bootstrap_and_last_platform_admin_guard() -> None:
    admin_id = _bootstrap_admin()

    session = get_session_factory(TEST_DATABASE_URL)()
    try:
        with pytest.raises(AccessError) as exc_info:
            bootstrap_platform_admin(session, "admin2", "AnotherPass123!")
        assert exc_info.value.status_code == 409
        assert exc_info.value.code == "access.bootstrap_completed"
    finally:
        session.close()

    with TestClient(create_app()) as client:
        login = client.post(
            "/api/auth/login",
            json={"username": "admin", "password": "AdminPass123!", "client_type": "cli"},
        )
        assert login.status_code == 200
        headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

        # Cannot deactivate the last active platform admin
        res = client.post(f"/api/admin/users/{admin_id}/deactivate", headers=headers)
        assert res.status_code == 409
        assert res.json()["code"] == "access.last_platform_admin"


def test_web_cookie_csrf_and_logout_revocation() -> None:
    _bootstrap_admin()

    with TestClient(create_app()) as client:
        # Unauthenticated returns 401
        assert client.get("/api/auth/session").status_code == 401

        login = client.post(
            "/api/auth/login",
            json={"username": "admin", "password": "AdminPass123!", "client_type": "web"},
        )
        assert login.status_code == 200
        body = login.json()
        assert body["access_token"] is None
        csrf = body["csrf_token"]
        assert csrf

        # Safe GET works with cookie
        session_res = client.get("/api/auth/session")
        assert session_res.status_code == 200
        assert session_res.json()["user"]["username"] == "admin"

        # Unsafe POST without CSRF header fails with 403
        no_csrf = client.post(
            "/api/admin/workspaces",
            json={"slug": "speech", "name": "Speech"},
        )
        assert no_csrf.status_code == 403
        assert no_csrf.json()["code"] == "access.csrf_failed"

        # Unsafe POST with valid CSRF succeeds
        with_csrf = client.post(
            "/api/admin/workspaces",
            json={"slug": "speech", "name": "Speech"},
            headers={"X-CSRF-Token": csrf},
        )
        assert with_csrf.status_code == 201

        # Logout revokes session
        logout = client.post("/api/auth/logout", headers={"X-CSRF-Token": csrf})
        assert logout.status_code == 204
        assert client.get("/api/auth/session").status_code == 401


def test_workspace_switch_module_gates_and_platform_admin_isolation() -> None:
    _bootstrap_admin()

    with TestClient(create_app()) as client:
        admin_token = client.post(
            "/api/auth/login",
            json={"username": "admin", "password": "AdminPass123!", "client_type": "cli"},
        ).json()["access_token"]
        admin_headers = {"Authorization": f"Bearer {admin_token}"}

        # Create two workspaces and two users (ws_admin and annotator)
        ws1 = client.post("/api/admin/workspaces", json={"slug": "speech", "name": "Speech"}, headers=admin_headers).json()
        ws2 = client.post("/api/admin/workspaces", json={"slug": "dialogue", "name": "Dialogue"}, headers=admin_headers).json()
        ws_admin = client.post(
            "/api/admin/users",
            json={"username": "lead", "password": "LeadPass123!"},
            headers=admin_headers,
        ).json()
        member = client.post(
            "/api/admin/users",
            json={"username": "lin", "password": "LinPass123!"},
            headers=admin_headers,
        ).json()

        # Platform admin without workspace membership gets 404 on workspace business module
        probe_admin = client.get(f"/api/workspaces/{ws1['id']}/modules/datasets/access", headers=admin_headers)
        assert probe_admin.status_code == 404

        # Add ws_admin and ordinary member to ws1
        assert client.put(
            f"/api/workspaces/{ws1['id']}/members",
            json={"user_id": ws_admin["id"], "is_workspace_admin": True},
            headers=admin_headers,
        ).status_code == 200
        assert client.put(
            f"/api/workspaces/{ws1['id']}/members",
            json={"user_id": member["id"], "is_workspace_admin": False},
            headers=admin_headers,
        ).status_code == 200

        # Login as ordinary member (CLI)
        lin_login = client.post(
            "/api/auth/login",
            json={"username": "lin", "password": "LinPass123!", "client_type": "cli"},
        ).json()
        lin_headers = {"Authorization": f"Bearer {lin_login['access_token']}"}
        assert lin_login["active_workspace_id"] == ws1["id"]
        assert lin_login["workspaces"][0]["modules"] == []

        # Missing module -> 403; non-member workspace -> 404
        assert client.get(f"/api/workspaces/{ws1['id']}/modules/datasets/access", headers=lin_headers).status_code == 403
        assert client.get(f"/api/workspaces/{ws2['id']}/modules/datasets/access", headers=lin_headers).status_code == 404
        assert client.post("/api/auth/active-workspace", json={"workspace_id": ws2["id"]}, headers=lin_headers).status_code == 404

        # Ordinary member cannot grant themselves modules
        assert client.put(
            f"/api/workspaces/{ws1['id']}/members/{member['id']}/modules",
            json={"modules": ["datasets"]},
            headers=lin_headers,
        ).status_code == 403

        # Workspace admin grants datasets + evaluations
        lead_token = client.post(
            "/api/auth/login",
            json={"username": "lead", "password": "LeadPass123!", "client_type": "cli"},
        ).json()["access_token"]
        lead_headers = {"Authorization": f"Bearer {lead_token}"}
        grant = client.put(
            f"/api/workspaces/{ws1['id']}/members/{member['id']}/modules",
            json={"modules": ["datasets", "evaluations"]},
            headers=lead_headers,
        )
        assert grant.status_code == 200
        assert grant.json()["modules"] == ["datasets", "evaluations"]

        assert client.get(f"/api/workspaces/{ws1['id']}/modules/datasets/access", headers=lin_headers).status_code == 200
        assert client.get(f"/api/workspaces/{ws1['id']}/modules/templates/access", headers=lin_headers).status_code == 403

        # Removing member revokes workspace access immediately
        assert client.delete(f"/api/workspaces/{ws1['id']}/members/{member['id']}", headers=lead_headers).status_code == 204
        assert client.get(f"/api/workspaces/{ws1['id']}/modules/datasets/access", headers=lin_headers).status_code == 404


def test_deactivation_and_password_reset_revoke_web_and_cli_sessions() -> None:
    _bootstrap_admin()

    with TestClient(create_app()) as admin_client, TestClient(create_app()) as web_client:
        admin_token = admin_client.post(
            "/api/auth/login",
            json={"username": "admin", "password": "AdminPass123!", "client_type": "cli"},
        ).json()["access_token"]
        admin_headers = {"Authorization": f"Bearer {admin_token}"}

        user = admin_client.post(
            "/api/admin/users",
            json={"username": "alice", "password": "AlicePass123!"},
            headers=admin_headers,
        ).json()

        # Login with both Web and CLI
        assert web_client.post(
            "/api/auth/login",
            json={"username": "alice", "password": "AlicePass123!", "client_type": "web"},
        ).status_code == 200
        cli_token = admin_client.post(
            "/api/auth/login",
            json={"username": "alice", "password": "AlicePass123!", "client_type": "cli"},
        ).json()["access_token"]
        cli_headers = {"Authorization": f"Bearer {cli_token}"}

        assert web_client.get("/api/auth/session").status_code == 200
        assert admin_client.get("/api/auth/session", headers=cli_headers).status_code == 200

        # Reset password revokes both sessions
        assert admin_client.post(
            f"/api/admin/users/{user['id']}/reset-password",
            json={"password": "NewAlicePass456!"},
            headers=admin_headers,
        ).status_code == 200
        assert web_client.get("/api/auth/session").status_code == 401
        assert admin_client.get("/api/auth/session", headers=cli_headers).status_code == 401

        # Re-login with new password works
        cli_token2 = admin_client.post(
            "/api/auth/login",
            json={"username": "alice", "password": "NewAlicePass456!", "client_type": "cli"},
        ).json()["access_token"]
        assert admin_client.get("/api/auth/session", headers={"Authorization": f"Bearer {cli_token2}"}).status_code == 200

        # Deactivate revokes session and blocks re-login
        assert admin_client.post(f"/api/admin/users/{user['id']}/deactivate", headers=admin_headers).status_code == 200
        assert admin_client.get("/api/auth/session", headers={"Authorization": f"Bearer {cli_token2}"}).status_code == 401
        assert admin_client.post(
            "/api/auth/login",
            json={"username": "alice", "password": "NewAlicePass456!", "client_type": "cli"},
        ).status_code == 401


def test_login_rate_limiting() -> None:
    _bootstrap_admin()

    with TestClient(create_app()) as client:
        for _ in range(5):
            res = client.post(
                "/api/auth/login",
                json={"username": "admin", "password": "WrongPassword!", "client_type": "cli"},
            )
            assert res.status_code == 401
            assert res.json()["code"] == "access.invalid_credentials"

        blocked = client.post(
            "/api/auth/login",
            json={"username": "admin", "password": "AdminPass123!", "client_type": "cli"},
        )
        assert blocked.status_code == 429
        assert blocked.json()["code"] == "access.rate_limited"


def test_strict_schema_rejects_unknown_fields_and_invalid_enums() -> None:
    _bootstrap_admin()

    with TestClient(create_app()) as client:
        # Unknown field rejected by CedarInputSchema (extra="forbid")
        extra = client.post(
            "/api/auth/login",
            json={"username": "admin", "password": "AdminPass123!", "client_type": "cli", "unexpected": True},
        )
        assert extra.status_code == 422

        # Invalid StrEnum value rejected
        bad_enum = client.post(
            "/api/auth/login",
            json={"username": "admin", "password": "AdminPass123!", "client_type": "mobile"},
        )
        assert bad_enum.status_code == 422


def test_management_command_bootstrap_admin(capsys: pytest.CaptureFixture[str]) -> None:
    from apps.api.cmd.__main__ import main as run_cmd

    assert run_cmd(["bootstrap-admin", "--username", "rootadmin", "--password", "RootPass123!"]) == 0
    assert "rootadmin" in capsys.readouterr().out

    # Second bootstrap must fail cleanly with non-zero exit code
    assert run_cmd(["bootstrap-admin", "--username", "rootadmin2", "--password", "RootPass123!"]) == 1
    assert "access.bootstrap_completed" in capsys.readouterr().err

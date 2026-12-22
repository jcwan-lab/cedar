from collections.abc import Generator
import json
import os
from pathlib import Path
import sys
from typing import Any
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from apps.api.core.security import login_rate_limiter
from apps.api.core.settings import clear_settings_cache
from apps.api.db.session import get_engine, get_session_factory
from apps.api.main import create_app
from apps.api.services.access import bootstrap_platform_admin
from apps.cli import __main__ as cli

TEST_DATABASE_URL = os.environ.get(
    "CEDAR_TEST_DATABASE_URL",
    "postgresql+psycopg://cedar:cedar_dev_password@127.0.0.1:5432/cedar_test",
)


@pytest.fixture(autouse=True)
def clean_cli_test_env(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> Generator[None, None, None]:
    monkeypatch.setenv("CEDAR_DATABASE_URL", TEST_DATABASE_URL)
    monkeypatch.setenv("CEDAR_CONFIG_DIR", str(tmp_path))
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


def test_cli_login_workspace_switch_and_logout_roundtrip(
    capsys: pytest.CaptureFixture[str],
) -> None:
    session = get_session_factory(TEST_DATABASE_URL)()
    try:
        admin = bootstrap_platform_admin(session, "admin", "AdminPass123!")
    finally:
        session.close()

    with TestClient(create_app()) as client:
        # Prepare two workspaces and add admin to both
        admin_token = client.post(
            "/api/auth/login",
            json={"username": "admin", "password": "AdminPass123!", "client_type": "cli"},
        ).json()["access_token"]
        headers = {"Authorization": f"Bearer {admin_token}"}
        ws1 = client.post("/api/admin/workspaces", json={"slug": "speech", "name": "Speech"}, headers=headers).json()
        ws2 = client.post("/api/admin/workspaces", json={"slug": "dialogue", "name": "Dialogue"}, headers=headers).json()
        client.put(f"/api/workspaces/{ws1['id']}/members", json={"user_id": str(admin.id), "is_workspace_admin": True}, headers=headers)
        client.put(f"/api/workspaces/{ws2['id']}/members", json={"user_id": str(admin.id), "is_workspace_admin": True}, headers=headers)

        def fake_api_request(
            _base_url: str,
            method: str,
            path: str,
            token: str | None = None,
            payload: dict[str, Any] | None = None,
        ) -> tuple[int, dict[str, Any] | None]:
            req_headers = {"Authorization": f"Bearer {token}"} if token else {}
            res = client.request(method, path, headers=req_headers, json=payload)
            body = res.json() if res.content else None
            return res.status_code, body

        with patch.object(cli, "api_request", side_effect=fake_api_request):
            with patch.object(sys, "argv", ["cedar", "login", "--username", "admin", "--password", "AdminPass123!"]):
                assert cli.main() == 0
            login_out = json.loads(capsys.readouterr().out)
            assert login_out["username"] == "admin"
            assert len(login_out["workspaces"]) == 2

            with patch.object(sys, "argv", ["cedar", "whoami"]):
                assert cli.main() == 0
            who_out = json.loads(capsys.readouterr().out)
            assert who_out["user"]["username"] == "admin"

            with patch.object(sys, "argv", ["cedar", "workspace", "use", "speech"]):
                assert cli.main() == 0
            use_out = json.loads(capsys.readouterr().out)
            assert use_out["active_workspace_id"] == ws1["id"]

            with patch.object(sys, "argv", ["cedar", "logout"]):
                assert cli.main() == 0
            assert json.loads(capsys.readouterr().out)["logged_out"] is True

            # Subsequent whoami fails after logout
            with patch.object(sys, "argv", ["cedar", "whoami"]):
                assert cli.main() == 1
            assert capsys.readouterr().err

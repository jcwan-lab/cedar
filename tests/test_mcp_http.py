from dataclasses import replace
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from apps.api.core.settings import MCPSettings, get_settings
from apps.api.main import create_app

URL = "http://127.0.0.1:8000"
LOCAL = ("127.0.0.1", 4888)
HEADERS = {"Accept": "application/json, text/event-stream"}
LIST = {"jsonrpc": "2.0", "method": "tools/list", "id": 1}


def test_http_is_opt_in(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CEDAR_MCP_HTTP_ENABLED", raising=False)
    assert not MCPSettings.from_env().http_enabled
    with TestClient(create_app(replace(get_settings(), mcp=MCPSettings()))) as client:
        assert client.post("/mcp", json=LIST).status_code == 404
        assert client.get("/api/health").json() == {"status": "ok"}
    monkeypatch.setenv("CEDAR_MCP_HTTP_ENABLED", "true")
    assert MCPSettings.from_env().http_enabled


def test_local_boundary_and_no_fallback() -> None:
    cfg = replace(get_settings(), mcp=MCPSettings(http_enabled=True, session_token="ignored"))
    application = create_app(cfg)
    with TestClient(application, base_url=URL, client=LOCAL, follow_redirects=False) as client:
        assert client.get("/api/health").is_success
        assert "/mcp" not in application.openapi()["paths"]
        response = client.post("/mcp", json=LIST, headers={"Cookie": "cedar_session=ignored"})
        assert response.status_code == 401 and response.headers["WWW-Authenticate"] == "Bearer"
        assert response.headers["X-Request-ID"]
        for key, value, code in (
            ("Origin", "https://untrusted.invalid", 403),
            ("Origin", "http://127.0.0.1:8001", 403),
            ("Host", "untrusted.invalid", 421),
            ("X-Forwarded-For", "127.0.0.1", 403),
            ("Authorization", "Basic ignored", 401),
        ):
            assert client.post("/mcp", json=LIST, headers={key: value}).status_code == code
        assert client.get("/mcp").status_code == client.delete("/mcp").status_code == 405
    with TestClient(application, base_url=URL, client=("192.0.2.5", 1234)) as remote:
        assert remote.post("/mcp", json=LIST).status_code == 403


def test_http_protocol_and_lifespan_restart(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("apps.mcp.transports.http.authenticate_local_request", lambda _: UUID(int=1))
    application = create_app(replace(get_settings(), mcp=MCPSettings(http_enabled=True)))
    for _ in range(2):
        with TestClient(application, base_url=URL, client=LOCAL, follow_redirects=False) as client:
            result = client.post("/mcp", headers=HEADERS | {"Origin": URL}, json=LIST)
            assert result.status_code == 200 and result.headers["content-type"].startswith("text/event-stream")
            assert "inspect_attempt" in result.text and "list_workspaces" not in result.text
            assert "mcp-session-id" not in result.headers
            assert client.post("/mcp", json=LIST, headers=HEADERS | {"MCP-Protocol-Version": "bad"}).status_code == 400
            assert client.post("/mcp", json=LIST, headers={"Accept": "application/json"}).status_code == 406
            assert client.post("/mcp", json=LIST, headers=HEADERS).is_success

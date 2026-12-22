from dataclasses import replace
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from apps.api.cmd.check_mcp_http import main
from apps.api.core.mcp_http import validate_mcp_http
from apps.api.core.settings import AppSettings, MCPSettings
from apps.api.enums.mcp import MCPHttpMode
from apps.api.main import create_app

ORIGIN = "https://mcp.example.test"


@pytest.fixture(scope="module")
def keyfile(tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("mcp") / "sign.pem"
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    path.write_bytes(key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    ))
    return path


@pytest.fixture
def remote(monkeypatch: pytest.MonkeyPatch, keyfile: Path) -> None:
    for name, value in {
        "CEDAR_MCP_HTTP_MODE": "remote",
        "CEDAR_MCP_HTTP_ENABLED": "true",
        "CEDAR_OAUTH_ISSUER": ORIGIN,
        "CEDAR_MCP_ALLOWED_ORIGINS": f"{ORIGIN}, https://client.example.test:8443",
        "CEDAR_MCP_TRUSTED_PROXIES": "127.0.0.1, ::1",
        "CEDAR_OAUTH_SIGNING_KEY_FILE": str(keyfile),
        "CEDAR_COOKIE_SECURE": "true",
        "CEDAR_MCP_OAUTH_CONFIG": "",
        "CEDAR_MCP_SESSION_TOKEN": "",
    }.items():
        monkeypatch.setenv(name, value)


def test_local_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CEDAR_MCP_HTTP_MODE", raising=False)
    assert MCPSettings.from_env().http_mode is MCPHttpMode.LOCAL
    with pytest.raises(SystemExit, match="remote"):
        main()


def test_remote_preflight_only(remote: None, capsys: pytest.CaptureFixture[str]) -> None:
    cfg = AppSettings.from_env()
    assert cfg.mcp.http_mode is MCPHttpMode.REMOTE
    assert cfg.mcp.trusted_proxies == ("127.0.0.1", "::1")
    assert cfg.mcp.allowed_origins == (ORIGIN, "https://client.example.test:8443")
    main()
    assert "remains disabled" in capsys.readouterr().out
    with pytest.raises(ValueError, match="configuration-only"):
        create_app(cfg)
    with pytest.raises(ValueError, match="CEDAR_COOKIE_SECURE"):
        create_app(replace(cfg, auth=replace(cfg.auth, cookie_secure=None)))


@pytest.mark.parametrize(("name", "value"), [
    ("MCP_HTTP_MODE", ""),
    ("MCP_HTTP_MODE", "public"),
    ("MCP_HTTP_MODE", "local"),
    ("MCP_HTTP_ENABLED", "false"),
    ("MCP_OAUTH_CONFIG", "external"),
    ("MCP_SESSION_TOKEN", "unexpected"),
    ("COOKIE_SECURE", ""),
    ("COOKIE_SECURE", "false"),
    ("OAUTH_ISSUER", ""),
    ("OAUTH_SIGNING_KEY_FILE", ""),
    ("MCP_TRUSTED_PROXIES", ""),
    ("MCP_TRUSTED_PROXIES", "*"),
    ("MCP_TRUSTED_PROXIES", "127.0.0.1,"),
    ("MCP_TRUSTED_PROXIES", "0.0.0.0/0"),
    ("MCP_TRUSTED_PROXIES", "::"),
    ("MCP_TRUSTED_PROXIES", "::1,0:0:0:0:0:0:0:1"),
    ("MCP_ALLOWED_ORIGINS", ""),
    ("MCP_ALLOWED_ORIGINS", "https://other.example.test"),
    ("MCP_ALLOWED_ORIGINS", f"{ORIGIN},{ORIGIN}"),
    ("MCP_ALLOWED_ORIGINS", f"{ORIGIN},*"),
])
def test_invalid_config(remote: None, monkeypatch: pytest.MonkeyPatch, name: str, value: str) -> None:
    monkeypatch.setenv("CEDAR_" + name, value)
    with pytest.raises(ValueError):
        validate_mcp_http(AppSettings.from_env())


@pytest.mark.parametrize("origin", [
    "http://mcp.example.test", "https://localhost", "https://127.0.0.1", "https://[::1]",
    "https://*.example.test", "https://user@mcp.example.test", ORIGIN + "/", ORIGIN + "/mcp",
    ORIGIN + "?foo", ORIGIN + "#abc", ORIGIN + ":0",
])
def test_exact_https_origin(remote: None, monkeypatch: pytest.MonkeyPatch, origin: str) -> None:
    monkeypatch.setenv("CEDAR_OAUTH_ISSUER", origin)
    monkeypatch.setenv("CEDAR_MCP_ALLOWED_ORIGINS", origin)
    with pytest.raises(ValueError, match="HTTPS"):
        validate_mcp_http(AppSettings.from_env())


def test_invalid_key(remote: None, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    path = tmp_path / "missing.pem"
    monkeypatch.setenv("CEDAR_OAUTH_SIGNING_KEY_FILE", str(path))
    with pytest.raises(SystemExit, match="CEDAR_OAUTH_SIGNING_KEY_FILE"):
        main()
    path.write_text("invalid key")
    with pytest.raises(SystemExit, match="CEDAR_OAUTH_SIGNING_KEY_FILE"):
        main()


@pytest.mark.parametrize("names", ["inspect_attempt,inspect_attempt", "unknown", "list_workspaces,"])
def test_invalid_oauth_tools(monkeypatch: pytest.MonkeyPatch, names: str) -> None:
    monkeypatch.setenv("CEDAR_MCP_OAUTH_TOOLS", names)
    monkeypatch.setenv("CEDAR_MCP_HTTP_ENABLED", "true")
    monkeypatch.setenv("CEDAR_OAUTH_ISSUER", "http://127.0.0.1:8000")
    with pytest.raises(ValueError, match="CEDAR_MCP_OAUTH_TOOLS"):
        create_app(AppSettings.from_env())


def test_oauth_tools_require_builtin_issuer() -> None:
    mcp = MCPSettings(http_enabled=True, oauth_tools=("list_workspaces",))
    with pytest.raises(ValueError, match="CEDAR_MCP_OAUTH_TOOLS"):
        create_app(replace(AppSettings.from_env(), mcp=mcp))

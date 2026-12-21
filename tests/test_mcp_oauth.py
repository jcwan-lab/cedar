import json
import time
from dataclasses import replace
from pathlib import Path
from uuid import UUID

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from jwt.exceptions import PyJWKClientConnectionError

from apps.api.core.settings import MCPSettings, get_settings
from apps.api.main import create_app
from mcp_oauth_support import BASE, ISSUER, LIST, LOCAL, METADATA, RESOURCE, LocalIssuer


@pytest.fixture
def issuer(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> LocalIssuer:
    return LocalIssuer(tmp_path / "oauth.json", monkeypatch, {"alice": UUID(int=1)})


def test_oauth_metadata_and_challenge(issuer: LocalIssuer) -> None:
    app = create_app(replace(get_settings(), mcp=issuer.settings))
    with TestClient(app, base_url=BASE, client=LOCAL) as client:
        denied = client.post("/mcp", json=LIST)
        assert denied.status_code == 401
        assert f'resource_metadata="{BASE}{METADATA}"' in denied.headers["WWW-Authenticate"]
        assert 'scope="cedar.read"' in denied.headers["WWW-Authenticate"]
        metadata = client.get(METADATA)
        assert metadata.status_code == 200
        assert metadata.json()["resource"] == RESOURCE
        assert metadata.json()["authorization_servers"] == [ISSUER]
        assert metadata.json()["scopes_supported"] == ["cedar.read"]
        assert "alice" not in metadata.text and "bindings" not in metadata.text
        assert client.get(METADATA, headers={"host": "localhost"}).status_code == 421
        assert client.post("/mcp", headers={"Origin": "https://untrusted.invalid"}).status_code == 403
    with TestClient(create_app(replace(get_settings(), mcp=MCPSettings(http_enabled=True)))) as client:
        assert client.get(METADATA).status_code == 404


def test_oauth_token_and_scope_boundaries(issuer: LocalIssuer) -> None:
    with TestClient(create_app(replace(get_settings(), mcp=issuer.settings)), base_url=BASE, client=LOCAL) as client:
        for headers in (
            issuer.headers("alice", iss=ISSUER + "/"),
            issuer.headers("alice", aud=BASE + "/api"),
            issuer.headers("alice", exp=1),
            issuer.headers("alice", exp=None),
            issuer.headers("alice", aud=[RESOURCE, BASE + "/api"]),
            issuer.headers("alice", scope=["cedar.read"]),
            issuer.headers("alice", nbf=int(time.time()) + 300),
            issuer.headers("alice", typ="JWT"),
            issuer.headers("alice", kid="unknown"),
            {"Authorization": "Bearer invalid"},
        ):
            result = client.post("/mcp", json=LIST, headers=headers)
            assert result.status_code == 401 and "invalid_token" in result.headers["WWW-Authenticate"]
            assert not result.content
        insufficient = client.post("/mcp", json=LIST, headers=issuer.headers("alice", scope="cedar.read.other"))
        assert insufficient.status_code == 403
        assert 'error="insufficient_scope"' in insufficient.headers["WWW-Authenticate"]
        unmapped = client.post("/mcp", json=LIST, headers=issuer.headers("unknown", user_id=str(UUID(int=1))))
        assert unmapped.status_code == 403 and not unmapped.content
        issuer.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        assert client.post("/mcp", json=LIST, headers=issuer.headers("alice")).status_code == 401


def test_oauth_keys_unavailable(issuer: LocalIssuer, monkeypatch: pytest.MonkeyPatch) -> None:
    def offline(_client: jwt.PyJWKClient) -> None:
        raise PyJWKClientConnectionError("internal test detail")

    monkeypatch.setattr(jwt.PyJWKClient, "fetch_data", offline)
    with TestClient(create_app(replace(get_settings(), mcp=issuer.settings)), base_url=BASE, client=LOCAL) as client:
        response = client.post("/mcp", json=LIST, headers=issuer.headers("alice"))
        assert response.status_code == 503 and not response.content


def test_oauth_bad_config_never_falls_back(issuer: LocalIssuer, tmp_path: Path) -> None:
    config = issuer.config.model_dump(mode="json")
    for bad in ({"issuer": "http://insecure.invalid"}, {"resource": "https://remote.example.org/mcp"},
                {"bindings": []}, {"bindings": config["bindings"] * 2}, {"jwks_uri": "file:///keys"},
                {"unexpected": True}):
        (tmp_path / "oauth.json").write_text(json.dumps(config | bad))
        with pytest.raises(ValueError, match="CEDAR_MCP_OAUTH_CONFIG"):
            create_app(replace(get_settings(), mcp=issuer.settings))

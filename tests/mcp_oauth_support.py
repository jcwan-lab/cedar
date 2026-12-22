import json
import time
from pathlib import Path
from uuid import UUID

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from apps.api.core.settings import MCPSettings
from apps.mcp.auth.oauth import OAuthConfig, SubjectBinding

BASE = "http://127.0.0.1"
RESOURCE = BASE + "/mcp"
METADATA = "/.well-known/oauth-protected-resource/mcp"
ISSUER = "https://issuer.example.org"
LOCAL = ("127.0.0.1", 5022)
LIST = {"jsonrpc": "2.0", "method": "tools/list", "id": 1}
ACCEPT = {"Accept": "application/json, text/event-stream"}


class LocalIssuer:
    """Sign temporary test access tokens. Only the issuer's HTTPS response is replaced."""

    def __init__(self, path: Path, monkeypatch: pytest.MonkeyPatch, bindings: dict[str, UUID]) -> None:
        self.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(self.key.public_key()))
        jwk.update(kid="first", alg="RS256", use="sig")
        monkeypatch.setattr(jwt.PyJWKClient, "fetch_data", lambda _: {"keys": [jwk]})
        self.config = OAuthConfig.model_validate({
            "issuer": ISSUER, "resource": RESOURCE, "jwks_uri": ISSUER + "/keys",
            "bindings": [SubjectBinding(subject=sub, user_id=uid) for sub, uid in bindings.items()],
        })
        path.write_text(self.config.model_dump_json())
        self.settings = MCPSettings(http_enabled=True, oauth_config=str(path))

    def headers(self, subject: str, *, typ: str = "at+jwt", kid: str = "first",
                **overrides: object) -> dict[str, str]:
        now = int(time.time())
        token = jwt.encode(
            {"iss": ISSUER, "sub": subject, "aud": RESOURCE, "exp": now + 120, "iat": now,
             "scope": "cedar.read", **overrides},
            self.key, algorithm="RS256", headers={"typ": typ, "kid": kid},
        )
        return {**ACCEPT, "Authorization": f"Bearer {token}"}

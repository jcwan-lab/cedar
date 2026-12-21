"""OAuth resource server for local integration with a single trusted issuer."""

from pathlib import Path
from typing import Annotated, Literal, Self
from uuid import UUID

import jwt
from jwt.exceptions import PyJWKClientConnectionError, PyJWKSetError
from mcp.server.auth.handlers.metadata import ProtectedResourceMetadataHandler
from mcp.server.auth.routes import build_resource_metadata_url
from mcp.shared.auth import ProtectedResourceMetadata
from pydantic import (
    AnyHttpUrl,
    BaseModel,
    ConfigDict,
    Field,
    UrlConstraints,
    ValidationError,
    field_validator,
    model_validator,
)
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker
from starlette.requests import Request
from starlette.responses import Response

from apps.api.db.session import get_session_factory
from apps.api.schemas.oauth import READ_SCOPE
from apps.api.services.access import is_active_user
from apps.api.services.oauth.grants import load_access
from apps.api.services.oauth.signing import AccessVerifier

# A trailing slash is significant in issuer identifiers.
IssuerURL = Annotated[AnyHttpUrl, UrlConstraints(allowed_schemes=["https"], preserve_empty_path=True)]


class SubjectBinding(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    subject: str = Field(min_length=1)
    user_id: UUID


class OAuthConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    resource: AnyHttpUrl
    issuer: IssuerURL
    jwks_uri: IssuerURL
    bindings: tuple[SubjectBinding, ...] = Field(min_length=1)

    @field_validator("resource", "issuer", "jwks_uri")
    @classmethod
    def check_url(cls, url: AnyHttpUrl) -> AnyHttpUrl:
        if any(v is not None for v in (url.username, url.password, url.query, url.fragment)):
            raise ValueError("Expected a URL without credentials, query or fragment")
        return url

    @model_validator(mode="after")
    def check_policy(self) -> Self:
        if self.resource.host not in {"127.0.0.1", "localhost", "[::1]"} or self.resource.path != "/mcp":
            raise ValueError("Expected the local /mcp resource")
        if len({row.subject for row in self.bindings}) != len(self.bindings):
            raise ValueError("Duplicate OAuth subject")
        return self

    @classmethod
    def load(cls, filename: str) -> Self:
        try:
            return cls.model_validate_json(Path(filename).read_bytes())
        except (OSError, ValidationError):
            raise ValueError("Cannot load CEDAR_MCP_OAUTH_CONFIG. Check file and OAuth settings.") from None


class _Header(BaseModel):
    alg: Literal["RS256"]
    typ: Literal["at+jwt", "application/at+jwt"]
    kid: str = Field(min_length=1)


class _Claims(BaseModel):
    model_config = ConfigDict(strict=True)
    sub: str = Field(min_length=1)
    scope: str = ""
    exp: int
    iat: int


class OAuthDenied(Exception):
    """An authenticated subject has no matching local authorization."""


class InsufficientScope(OAuthDenied):
    pass


class OAuthUnavailable(Exception):
    pass


class OAuthDiscovery:
    """Advertise the issuer without accepting any access tokens by default."""

    def __init__(self, resource: AnyHttpUrl, issuer: AnyHttpUrl) -> None:
        self.resource = resource
        self.issuer = issuer
        self.metadata_url = build_resource_metadata_url(resource)

    def authenticate(self, request: Request) -> UUID:
        raise PermissionError

    async def metadata(self, request: Request) -> Response:
        metadata = ProtectedResourceMetadata(
            resource=self.resource,
            authorization_servers=[self.issuer],
            scopes_supported=[READ_SCOPE],
            resource_name="CEDAR MCP",
        )
        return await ProtectedResourceMetadataHandler(metadata).handle(request)

    def challenge(self, error: Literal["invalid_token", "insufficient_scope"] | None = None) -> Response:
        value = f'Bearer resource_metadata="{self.metadata_url}", scope="{READ_SCOPE}"'
        if error:
            value += f', error="{error}"'
        return Response(
            status_code=403 if error == "insufficient_scope" else 401,
            headers={"WWW-Authenticate": value, "Cache-Control": "no-store"},
        )


def _bearer(request: Request) -> str:
    headers = request.headers.getlist("authorization")
    if len(headers) != 1:
        raise PermissionError
    scheme, _, token = headers[0].partition(" ")
    if scheme.lower() != "bearer" or not token or len(token) > 16384:
        raise PermissionError
    return token


class BuiltinResource(OAuthDiscovery):
    def __init__(self, verifier: AccessVerifier, sessions: sessionmaker[Session]) -> None:
        super().__init__(AnyHttpUrl(verifier.resource), AnyHttpUrl(verifier.issuer))
        self.verifier = verifier
        self.sessions = sessions

    def authenticate(self, request: Request) -> UUID:
        raw = _bearer(request)
        try:
            with self.sessions() as db:
                access = load_access(db, self.verifier, raw)
        except SQLAlchemyError:
            raise OAuthUnavailable from None
        if not access or not access.subject:
            raise PermissionError
        return UUID(access.subject)


class OAuthResource(OAuthDiscovery):
    def __init__(self, config: OAuthConfig) -> None:
        super().__init__(config.resource, config.issuer)
        self.config = config
        self._bindings = {row.subject: row.user_id for row in config.bindings}
        self._keys = jwt.PyJWKClient(str(config.jwks_uri), timeout=5, lifespan=300)

    def authenticate(self, request: Request) -> UUID:
        token = _bearer(request)
        try:
            # Unverified fields only select a key in the configured issuer's JWKS.
            header = _Header.model_validate(jwt.get_unverified_header(token))
            key = self._keys.get_signing_key(header.kid)
            if key.algorithm_name != "RS256":
                raise PermissionError
            claims = _Claims.model_validate(
                jwt.decode(
                    token,
                    key,
                    algorithms=["RS256"],
                    issuer=str(self.config.issuer),
                    audience=str(self.config.resource),
                    options={"require": ["iss", "aud", "sub", "exp", "iat"], "strict_aud": True},
                )
            )
        except (PyJWKClientConnectionError, PyJWKSetError):
            raise OAuthUnavailable from None
        except (jwt.PyJWTError, ValidationError, ValueError, TypeError):
            raise PermissionError from None

        if claims.exp <= claims.iat:
            raise PermissionError
        if READ_SCOPE not in claims.scope.split(" "):
            raise InsufficientScope
        user_id = self._bindings.get(claims.sub)
        if user_id is None:
            raise OAuthDenied
        with get_session_factory()() as db:
            if not is_active_user(db, user_id):
                raise OAuthDenied
        return user_id

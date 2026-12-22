"""MCP SDK adapter. A provider belongs to one authorization request, never to a user session."""

import re
from uuid import UUID

from mcp.server.auth.middleware.client_auth import (
    AuthenticationError,
    ClientAuthenticator,
)
from mcp.server.auth.provider import (
    AccessToken,
    AuthorizationCode,
    AuthorizationParams,
    AuthorizeError,
    OAuthAuthorizationServerProvider,
    RefreshToken,
    RegistrationError,
    TokenError,
)
from mcp.shared.auth import OAuthClientInformationFull, OAuthToken
from pydantic import AnyUrl
from sqlalchemy.orm import Session, sessionmaker
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request

from apps.api.core.security import generate_token
from apps.api.schemas.oauth import READ_SCOPE, LocalIssuer
from apps.api.services.oauth import grants, tokens
from apps.api.services.oauth.clients import active_client, begin_request
from apps.api.services.oauth.signing import TokenSigner


class CedarOAuthProvider(OAuthAuthorizationServerProvider[AuthorizationCode, RefreshToken, AccessToken]):
    def __init__(self, issuer: LocalIssuer, sessions: sessionmaker[Session], signer: TokenSigner) -> None:
        self.issuer = issuer
        self.signer = signer
        self.raw_callback: str | None = None
        self.sessions = sessions
        self.binding = generate_token()
        self.pending_id: UUID | None = None

    def _lookup(self, client_id: str, secret: str | None) -> OAuthClientInformationFull | None:
        with self.sessions() as db:
            client = active_client(db, client_id, secret=secret)
        if not client:
            return None
        # Neither the secret nor its hash belongs in the SDK's public client descriptor.
        return OAuthClientInformationFull(
            client_id=client.client_id,
            client_name=client.name,
            scope=client.scope,
            redirect_uris=[AnyUrl(uri) for uri in client.redirect_uris],
            token_endpoint_auth_method="client_secret_post",
            grant_types=["authorization_code", "refresh_token"],
        )

    async def get_client(self, client_id: str) -> OAuthClientInformationFull | None:
        return await run_in_threadpool(self._lookup, client_id, None)

    async def authenticate_client(self, client_id: str, secret: str) -> OAuthClientInformationFull | None:
        if not secret:
            return None
        return await run_in_threadpool(self._lookup, client_id, secret)

    async def register_client(self, client_info: OAuthClientInformationFull) -> None:
        raise RegistrationError("invalid_client_metadata", "Dynamic client registration is disabled")

    def _begin(self, client_id: str, params: AuthorizationParams) -> UUID:
        with self.sessions.begin() as db:
            return begin_request(
                db,
                client_id=client_id,
                redirect_uri=str(params.redirect_uri),
                resource=self.issuer.resource,
                scope=READ_SCOPE,
                challenge=params.code_challenge,
                state=params.state,
                binding=self.binding,
            )

    async def authorize(self, client: OAuthClientInformationFull, params: AuthorizationParams) -> str:
        if (
            not client.client_id
            or not params.redirect_uri_provided_explicitly
            or params.resource != self.issuer.resource
        ):
            raise AuthorizeError("invalid_request", "Invalid client, redirect or resource")
        if params.scopes != [READ_SCOPE]:
            raise AuthorizeError("invalid_scope", "Expected cedar.read")
        if not re.fullmatch(r"[A-Za-z0-9_-]{43}", params.code_challenge):
            raise AuthorizeError("invalid_request", "Invalid S256 challenge")
        try:
            self.pending_id = await run_in_threadpool(self._begin, client.client_id, params)
        except PermissionError:
            raise AuthorizeError("unauthorized_client", "Registration unavailable") from None
        return f"/oauth/consent/{self.pending_id}"

    def _code(self, client_id: str, raw: str) -> AuthorizationCode | None:
        with self.sessions() as db:
            return tokens.load_code(db, client_id, raw, self.issuer.resource)

    async def load_authorization_code(
        self, client: OAuthClientInformationFull, authorization_code: str
    ) -> AuthorizationCode | None:
        if not client.client_id or not self.raw_callback:
            return None
        code = await run_in_threadpool(self._code, client.client_id, authorization_code)
        if code and self.raw_callback == str(code.redirect_uri):
            return code
        return None

    def _refresh(self, client_id: str, raw: str) -> RefreshToken | None:
        with self.sessions() as db:
            return tokens.load_refresh(db, client_id, raw, self.issuer.resource)

    async def load_refresh_token(
        self, client: OAuthClientInformationFull, refresh_token: str
    ) -> RefreshToken | None:
        if not client.client_id:
            return None
        return await run_in_threadpool(self._refresh, client.client_id, refresh_token)

    def _exchange(self, client_id: str, credential: AuthorizationCode | RefreshToken) -> OAuthToken | None:
        with self.sessions.begin() as db:
            if isinstance(credential, AuthorizationCode):
                return tokens.exchange_code(db, self.signer, client_id, self.issuer.resource, credential)
            return tokens.rotate_refresh(db, self.signer, client_id, self.issuer.resource, credential)

    async def _issue(
        self, client: OAuthClientInformationFull, credential: AuthorizationCode | RefreshToken
    ) -> OAuthToken:
        if (
            not client.client_id
            or client.client_id != credential.client_id
            or credential.resource != self.issuer.resource
        ):
            raise TokenError("invalid_grant")
        result = await run_in_threadpool(self._exchange, client.client_id, credential)
        # Raise only outside the transaction so replay revocation survives the protocol error.
        if result is None:
            raise TokenError("invalid_grant")
        return result

    async def exchange_authorization_code(
        self, client: OAuthClientInformationFull, authorization_code: AuthorizationCode
    ) -> OAuthToken:
        return await self._issue(client, authorization_code)

    async def exchange_refresh_token(
        self, client: OAuthClientInformationFull, refresh_token: RefreshToken, scopes: list[str]
    ) -> OAuthToken:
        if scopes != [READ_SCOPE]:
            raise TokenError("invalid_scope")
        return await self._issue(client, refresh_token)

    def _access(self, raw: str) -> AccessToken | None:
        with self.sessions() as db:
            return grants.load_access(db, self.signer.verifier, raw)

    async def load_access_token(self, token: str) -> AccessToken | None:
        return await run_in_threadpool(self._access, token)

    def _revoke(self, token: AccessToken | RefreshToken) -> None:
        with self.sessions.begin() as db:
            grants.revoke_credential(db, self.signer.verifier, token)

    async def revoke_token(self, token: AccessToken | RefreshToken) -> None:
        await run_in_threadpool(self._revoke, token)


class CedarClientAuthenticator(ClientAuthenticator):
    """The SDK's default authenticator expects recoverable client secrets."""

    def __init__(self, provider: CedarOAuthProvider) -> None:
        super().__init__(provider)
        self.cedar = provider

    async def authenticate_request(self, request: Request) -> OAuthClientInformationFull:
        form = await request.form()
        client_id, secret = form.get("client_id"), form.get("client_secret")
        if (
            "authorization" not in request.headers
            and len(form.multi_items()) == len(form)
            and isinstance(client_id, str)
            and isinstance(secret, str)
            and "\x00" not in client_id
        ):
            client = await self.cedar.authenticate_client(client_id, secret)
            if client:
                return client
        raise AuthenticationError("Invalid client credentials")

"""Local OAuth protocol endpoints, mounted only for the built-in issuer."""

from mcp.server.auth.handlers.authorize import AuthorizationHandler
from mcp.server.auth.handlers.metadata import MetadataHandler
from mcp.server.auth.handlers.revoke import RevocationHandler
from mcp.server.auth.handlers.token import TokenHandler
from mcp.server.transport_security import RequestBodyLimitMiddleware
from pydantic import AnyHttpUrl
from sqlalchemy.orm import Session, sessionmaker
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route, request_response

from apps.api.core.local_http import local_rejection
from apps.api.routers.oauth.consent import COOKIE, PRIVATE, ConsentRoutes
from apps.api.routers.oauth.grants import GrantRoutes
from apps.api.schemas.oauth import READ_SCOPE, CodeBinding, LocalIssuer, checked_url
from apps.api.services.oauth.clients import REQUEST_TTL
from apps.api.services.oauth.provider import (
    CedarClientAuthenticator,
    CedarOAuthProvider,
)
from apps.api.services.oauth.signing import IssuerMetadata, TokenSigner


def invalid_request() -> Response:
    return JSONResponse({"error": "invalid_request"}, status_code=400, headers=PRIVATE)


class AuthorizationRoutes:
    def __init__(self, issuer: LocalIssuer, sessions: sessionmaker[Session], key_file: str | None) -> None:
        self.issuer = issuer
        self.sessions = sessions
        self.signer = TokenSigner(issuer, key_file)
        self.discovery = MetadataHandler(
            IssuerMetadata(
                jwks_uri=AnyHttpUrl(issuer.origin + "/oauth/jwks"),
                issuer=AnyHttpUrl(issuer.origin),
                authorization_endpoint=AnyHttpUrl(issuer.origin + "/authorize"),
                token_endpoint=AnyHttpUrl(issuer.origin + "/token"),
                revocation_endpoint=AnyHttpUrl(issuer.origin + "/revoke"),
                revocation_endpoint_auth_methods_supported=["client_secret_post"],
                grant_types_supported=["authorization_code", "refresh_token"],
                token_endpoint_auth_methods_supported=["client_secret_post"],
                scopes_supported=[READ_SCOPE],
                code_challenge_methods_supported=["S256"],
            )
        )

    def routes(self) -> list[Route]:
        token = RequestBodyLimitMiddleware(request_response(self.token), 16384)
        return [
            Route("/.well-known/oauth-authorization-server", self.metadata, methods=["GET"]),
            Route("/oauth/jwks", self.jwks, methods=["GET"]),
            Route("/authorize", self.authorize, methods=["GET"]),
            *ConsentRoutes(self.issuer, self.sessions).routes(),
            Route("/token", token, methods=["POST"]),
            Route(
                "/revoke", RequestBodyLimitMiddleware(request_response(self.revoke), 32768), methods=["POST"]
            ),
            *GrantRoutes(self.issuer, self.sessions).routes(),
        ]

    async def jwks(self, request: Request) -> Response:
        if rejection := local_rejection(request, self.issuer.resource):
            return rejection
        return JSONResponse(self.signer.jwks.model_dump(mode="json"), headers={"Cache-Control": "no-cache"})

    async def metadata(self, request: Request) -> Response:
        return local_rejection(request, self.issuer.resource) or await self.discovery.handle(request)

    async def authorize(self, request: Request) -> Response:
        if rejection := local_rejection(request, self.issuer.resource):
            return rejection
        if request.method != "GET":
            return Response(status_code=405, headers={"Allow": "GET"})
        query = request.query_params
        # Check before the SDK normalizes URLs or fills in an omitted redirect or PKCE method.
        if (
            len(query.multi_items()) != len(query)
            or query.get("code_challenge_method") != "S256"
            or len(query.get("state", "")) > 1024
            or len(query.get("client_id", "")) > 128
            or any("\x00" in value for value in query.values())
        ):
            return invalid_request()
        try:
            checked_url(query.get("redirect_uri", ""))
        except ValueError:
            return invalid_request()
        provider = CedarOAuthProvider(self.issuer, self.sessions, self.signer)
        response = await AuthorizationHandler(provider).handle(request)
        response.headers.update(PRIVATE)
        if provider.pending_id:
            response.set_cookie(
                COOKIE,
                provider.binding,
                httponly=True,
                samesite="lax",
                secure=self.issuer.origin.startswith("https:"),
                path=f"/oauth/consent/{provider.pending_id}",
                max_age=int(REQUEST_TTL.total_seconds()),
            )
        return response

    async def token(self, request: Request) -> Response:
        if rejection := local_rejection(request, self.issuer.resource):
            return rejection
        if request.headers.get("content-type", "").split(";")[0] != "application/x-www-form-urlencoded":
            return invalid_request()
        provider = CedarOAuthProvider(self.issuer, self.sessions, self.signer)
        form = await request.form()
        if len(form.multi_items()) != len(form) or form.get("resource") != self.issuer.resource:
            return invalid_request()
        if form.get("scope", READ_SCOPE) != READ_SCOPE:
            return JSONResponse({"error": "invalid_scope"}, status_code=400, headers=PRIVATE)
        # The SDK normalizes URLs during parsing. Compare the raw callback as well.
        if form.get("grant_type") == "authorization_code":
            try:
                binding = CodeBinding.model_validate(
                    {key: form.get(key) for key in ("redirect_uri", "code_verifier")}
                )
            except ValueError:
                return invalid_request()
            provider.raw_callback = binding.redirect_uri
        elif form.get("grant_type") != "refresh_token":
            return JSONResponse({"error": "unsupported_grant_type"}, status_code=400, headers=PRIVATE)
        return await TokenHandler(provider, CedarClientAuthenticator(provider)).handle(request)

    async def revoke(self, request: Request) -> Response:
        if rejection := local_rejection(request, self.issuer.resource):
            return rejection
        if request.headers.get("content-type", "").split(";")[0] != "application/x-www-form-urlencoded":
            return invalid_request()
        form = await request.form()
        if not form.get("token") or len(form.multi_items()) != len(form):
            return invalid_request()
        provider = CedarOAuthProvider(self.issuer, self.sessions, self.signer)
        response = await RevocationHandler(provider, CedarClientAuthenticator(provider)).handle(request)
        response.headers.update(PRIVATE)
        return response

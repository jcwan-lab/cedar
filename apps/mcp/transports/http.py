"""Local-only Streamable HTTP. A new stateless transport handles each authenticated POST."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from sqlalchemy.orm import Session, sessionmaker
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import Route
from starlette.types import Receive, Scope, Send

from apps.api.core.errors import AccessError
from apps.api.core.local_http import local_rejection
from apps.mcp.auth.http import authenticate_local_request, http_user, resolve_http_user
from apps.mcp.auth.oauth import InsufficientScope, OAuthDenied, OAuthDiscovery, OAuthUnavailable
from apps.mcp.server import create_server
from apps.mcp.tools import ENABLED_TOOLS, oauth_tools


class MCPHttpEndpoint:
    def __init__(
        self, sessions: sessionmaker[Session], oauth: OAuthDiscovery | None = None, *, tool_names: tuple[str, ...] = ()
    ) -> None:
        self.sessions = sessions
        self.oauth = oauth
        self.tools = oauth_tools(tool_names) if oauth else ENABLED_TOOLS
        self._manager: StreamableHTTPSessionManager | None = None

    def routes(self) -> list[Route]:
        routes = [Route("/mcp", endpoint=self, name="mcp")]
        if self.oauth:
            routes.append(Route(self.oauth.metadata_url.path, self._metadata, methods=["GET"]))
        return routes

    async def _metadata(self, request: Request) -> Response:
        if not self.oauth:
            return Response(status_code=404)
        rejection = local_rejection(request, str(self.oauth.resource))
        if rejection is not None:
            return rejection
        return await self.oauth.metadata(request)

    @asynccontextmanager
    async def run(self) -> AsyncIterator[None]:
        # SDK managers are single-use. Allocate one per FastAPI lifespan.
        # The only OAuth scope currently advertised is cedar.read.
        server = create_server(resolve_http_user, tools=self.tools, sessions=self.sessions)
        manager = StreamableHTTPSessionManager(server, stateless=True)
        async with manager.run():
            self._manager = manager
            try:
                yield
            finally:
                self._manager = None

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        request = Request(scope, receive)
        rejection = local_rejection(request, str(self.oauth.resource) if self.oauth else None)
        if rejection is not None:
            await rejection(scope, receive, send)
            return
        if request.method != "POST":
            await Response(status_code=405, headers={"Allow": "POST"})(scope, receive, send)
            return
        manager = self._manager
        if manager is None:
            await Response(status_code=503)(scope, receive, send)
            return
        try:
            authenticate = self.oauth.authenticate if self.oauth else authenticate_local_request
            user_id = await run_in_threadpool(authenticate, request)
        except (AccessError, PermissionError):
            if self.oauth:
                response = self.oauth.challenge("invalid_token" if "authorization" in request.headers else None)
            else:
                response = Response(status_code=401, headers={"WWW-Authenticate": "Bearer"})
            await response(scope, receive, send)
            return
        except OAuthDenied as exc:
            if self.oauth and isinstance(exc, InsufficientScope):
                response = self.oauth.challenge("insufficient_scope")
            else:
                response = Response(status_code=403)
            await response(scope, receive, send)
            return
        except OAuthUnavailable:
            await Response(status_code=503)(scope, receive, send)
            return

        handle = http_user.set(user_id)
        try:
            await manager.handle_request(scope, receive, send)
        finally:
            http_user.reset(handle)

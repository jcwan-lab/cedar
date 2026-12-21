from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager
import logging

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from apps.api.core.errors import CedarError
from apps.api.core.logging import configure_logging
from apps.api.core.middleware import RequestIDMiddleware
from apps.api.core.settings import AppSettings, get_settings
from apps.api.db.session import get_engine
from apps.api.routers.router import api_router
from apps.api.schemas.system import ErrorResponse

logger = logging.getLogger("cedar.api")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings: AppSettings = app.state.settings
    configure_logging(settings.server.log_level)

    engine = get_engine(settings.database.url)
    app.state.engine = engine
    logger.info("CEDAR API starting (version=%s)", settings.server.version)
    try:
        async with AsyncExitStack() as stack:
            if settings.mcp.http_enabled:
                await stack.enter_async_context(app.state.mcp_endpoint.run())
            yield
    finally:
        engine.dispose()
        logger.info("CEDAR API stopped; database pool disposed")


def create_app(settings: AppSettings | None = None) -> FastAPI:
    cfg = settings or get_settings()
    application = FastAPI(
        title=cfg.server.title,
        version=cfg.server.version,
        lifespan=lifespan,
    )

    application.state.settings = cfg
    if cfg.mcp.builtin_issuer and (not cfg.mcp.http_enabled or cfg.mcp.oauth_config):
        raise ValueError("CEDAR_OAUTH_ISSUER requires MCP HTTP and excludes CEDAR_MCP_OAUTH_CONFIG")
    if cfg.mcp.http_enabled:
        from pydantic import AnyHttpUrl

        from apps.api.db.session import get_session_factory
        from apps.api.routers.oauth.authorization import AuthorizationRoutes
        from apps.api.schemas.oauth import LocalIssuer
        from apps.mcp.auth.oauth import OAuthConfig, OAuthDiscovery, OAuthResource
        from apps.mcp.transports.http import MCPHttpEndpoint

        oauth: OAuthDiscovery | None = None
        if cfg.mcp.builtin_issuer:
            issuer = LocalIssuer(origin=cfg.mcp.builtin_issuer)
            oauth = OAuthDiscovery(AnyHttpUrl(issuer.resource), AnyHttpUrl(issuer.origin))
            routes = AuthorizationRoutes(issuer, get_session_factory(cfg.database.url), cfg.mcp.signing_key_file)
            application.router.routes.extend(routes.routes())
        elif cfg.mcp.oauth_config:
            oauth = OAuthResource(OAuthConfig.load(cfg.mcp.oauth_config))
        endpoint = MCPHttpEndpoint(oauth)
        application.state.mcp_endpoint = endpoint
        # An exact ASGI route avoids a slash redirect and preserves SDK streaming responses.
        application.router.routes.extend(endpoint.routes())

    if cfg.server.cors_origins:
        application.add_middleware(
            CORSMiddleware,
            allow_origins=list(cfg.server.cors_origins),
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )
    application.add_middleware(RequestIDMiddleware)

    @application.exception_handler(CedarError)
    def handle_cedar_error(_request: Request, exc: CedarError) -> JSONResponse:
        body = ErrorResponse(code=exc.code, message=exc.message, details=exc.details)
        return JSONResponse(status_code=exc.status_code, content=body.model_dump(exclude_none=True))

    @application.exception_handler(Exception)
    def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        request_id = getattr(request.state, "request_id", "unknown")
        logger.exception("Unhandled error request_id=%s: %s", request_id, exc)
        body = ErrorResponse(code="system.internal_error", message="Internal server error")
        return JSONResponse(status_code=500, content=body.model_dump())

    application.include_router(api_router)
    return application


app = create_app()

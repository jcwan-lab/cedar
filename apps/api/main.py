from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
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
    settings = get_settings()
    configure_logging(settings.server.log_level)

    engine = get_engine(settings.database.url)
    app.state.settings = settings
    app.state.engine = engine
    logger.info("CEDAR API starting (version=%s)", settings.server.version)
    try:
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

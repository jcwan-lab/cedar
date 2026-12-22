"""Serve the existing Web shell and its same-origin consent API on the issuer."""

from pathlib import Path

from mcp.server.transport_security import RequestBodyLimitMiddleware
from pydantic import ValidationError
from sqlalchemy.orm import Session, sessionmaker
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Route, request_response
from starlette.staticfiles import StaticFiles

from apps.api.core.deps import get_current_auth
from apps.api.core.errors import AccessError
from apps.api.core.local_http import local_rejection
from apps.api.enums.access import ClientType
from apps.api.schemas.oauth import ConsentSubmission, LocalIssuer
from apps.api.services.oauth.clients import pending_consent
from apps.api.services.oauth.consent import decide_consent, describe_consent

PRIVATE = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"}
COOKIE = "cedar_oauth_binding"
DIST = Path(__file__).resolve().parents[3] / "web" / "dist"
PAGE = "/oauth/consent/{request_id:uuid}"
PAGE_HEADERS = {
    **PRIVATE,
    "Vary": "Accept",
    "X-Frame-Options": "DENY",
    "Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
}


def web_page() -> Response:
    if not (DIST / "index.html").is_file() or not (DIST / "assets").is_dir():
        return Response(
            "Build CEDAR Web and restart the API to continue.", status_code=503, headers=PAGE_HEADERS
        )
    return FileResponse(DIST / "index.html", headers=PAGE_HEADERS)


class ConsentRoutes:
    def __init__(self, issuer: LocalIssuer, sessions: sessionmaker[Session]) -> None:
        self.issuer = issuer
        self.sessions = sessions

    def routes(self) -> list[Route]:
        decision = RequestBodyLimitMiddleware(request_response(self.submit), 4096)
        routes: list[Route] = [
            Route(PAGE, self.page, methods=["GET"]),
            Route(PAGE + "/details", self.details, methods=["GET"]),
            Route(PAGE + "/decision", decision, methods=["POST"]),
        ]
        if (DIST / "assets").is_dir():
            self.assets = StaticFiles(directory=DIST / "assets")
            routes.extend(
                [
                    Route("/assets/{asset:path}", self.asset, methods=["GET"]),
                    Route("/favicon.svg", self.favicon, methods=["GET"]),
                ]
            )
        return routes

    async def asset(self, request: Request) -> Response:
        if rejection := local_rejection(request, self.issuer.resource):
            return rejection
        return await self.assets.get_response(request.path_params["asset"], request.scope)

    async def favicon(self, request: Request) -> Response:
        return local_rejection(request, self.issuer.resource) or FileResponse(DIST / "favicon.svg")

    def page(self, request: Request) -> Response:
        if rejection := local_rejection(request, self.issuer.resource):
            return rejection
        with self.sessions() as db:
            pending = pending_consent(
                db, request.path_params["request_id"], request.cookies.get(COOKIE, ""), self.issuer.resource
            )
        if not pending:
            return Response(
                "Request expired or unavailable. Reconnect from your application.",
                status_code=404,
                headers=PAGE_HEADERS,
            )
        if "text/html" in request.headers.get("accept", ""):
            return web_page()
        return JSONResponse(pending.model_dump(mode="json"), headers=PRIVATE)

    def details(self, request: Request) -> Response:
        return self._authenticated(request, None)

    async def submit(self, request: Request) -> Response:
        if request.headers.getlist("origin") != [self.issuer.origin]:
            return Response(status_code=403, headers=PRIVATE)
        if request.headers.get("content-type", "").split(";")[0] != "application/json":
            return Response(status_code=415, headers=PRIVATE)
        try:
            submission = ConsentSubmission.model_validate_json(await request.body())
        except ValidationError:
            return Response(status_code=400, headers=PRIVATE)
        return await run_in_threadpool(self._authenticated, request, submission)

    def _authenticated(self, request: Request, submission: ConsentSubmission | None) -> Response:
        if rejection := local_rejection(request, self.issuer.resource):
            return rejection
        if "authorization" in request.headers:
            return Response(status_code=403, headers=PRIVATE)
        request_id = request.path_params["request_id"]
        binding = request.cookies.get(COOKIE, "")
        with self.sessions.begin() as db:
            try:
                auth = get_current_auth(request, db)
            except AccessError as exc:
                return Response(status_code=exc.status_code, headers=PRIVATE)
            if auth.client_type != ClientType.WEB:
                return Response(status_code=403, headers=PRIVATE)
            if submission is None:
                data = describe_consent(db, request_id, binding, self.issuer.resource, auth.user)
            else:
                data = decide_consent(db, request_id, binding, self.issuer.resource, auth.user, submission)
        if data is None:
            return Response(status_code=404, headers=PRIVATE)
        response = JSONResponse(data.model_dump(mode="json"), headers=PRIVATE)
        if submission:
            response.delete_cookie(
                COOKIE,
                path=f"/oauth/consent/{request_id}",
                secure=self.issuer.origin.startswith("https:"),
                httponly=True,
                samesite="lax",
            )
        return response

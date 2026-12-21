"""Self-service grant management uses only the local Web session."""

from pydantic import ValidationError
from sqlalchemy.orm import Session, sessionmaker
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from apps.api.core.deps import get_current_auth
from apps.api.core.errors import AccessError
from apps.api.core.local_http import local_rejection
from apps.api.enums.access import ClientType
from apps.api.routers.oauth.consent import PRIVATE, web_page
from apps.api.schemas.oauth import GrantQuery, LocalIssuer
from apps.api.services.oauth.grants import list_grants, revoke_owned


class GrantRoutes:
    def __init__(self, issuer: LocalIssuer, sessions: sessionmaker[Session]) -> None:
        self.issuer = issuer
        self.sessions = sessions

    def routes(self) -> list[Route]:
        return [
            Route("/oauth/grants", self.page, methods=["GET"]),
            Route("/oauth/grants/list", self.manage, methods=["GET"]),
            Route("/oauth/grants/{grant_id:uuid}", self.manage, methods=["DELETE"]),
        ]

    def page(self, request: Request) -> Response:
        return local_rejection(request, self.issuer.resource) or web_page()

    def manage(self, request: Request) -> Response:
        if rejection := local_rejection(request, self.issuer.resource):
            return rejection
        if "authorization" in request.headers or (
            request.method == "DELETE" and request.headers.getlist("origin") != [self.issuer.origin]
        ):
            return Response(status_code=403, headers=PRIVATE)
        with self.sessions.begin() as db:
            try:
                auth = get_current_auth(request, db)
            except AccessError as exc:
                return Response(status_code=exc.status_code, headers=PRIVATE)
            if auth.client_type != ClientType.WEB:
                return Response(status_code=403, headers=PRIVATE)
            if request.method == "DELETE":
                found = revoke_owned(db, auth.user.id, self.issuer.resource, request.path_params["grant_id"])
                return Response(status_code=204 if found else 404, headers=PRIVATE)
            try:
                query = GrantQuery.model_validate(dict(request.query_params))
            except ValidationError:
                return Response(status_code=400, headers=PRIVATE)
            page = list_grants(db, auth.user.id, self.issuer.resource, query.offset)
            return JSONResponse(page.model_dump(mode="json"), headers=PRIVATE)

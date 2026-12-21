"""Request-scoped identity for the local HTTP transport. No stdio or cookie fallback."""

from contextvars import ContextVar
from uuid import UUID

from sqlalchemy.orm import Session
from starlette.requests import Request

from apps.api.core.deps import get_current_auth
from apps.api.db.session import get_session_factory

http_user: ContextVar[UUID | None] = ContextVar("cedar_mcp_http_user", default=None)


def authenticate_local_request(request: Request) -> UUID:
    # Require exactly one nonempty header before calling the API's dual-mode authenticator.
    headers = request.headers.getlist("authorization")
    if len(headers) != 1 or not headers[0].strip():
        raise PermissionError
    with get_session_factory()() as db:
        return get_current_auth(request, db).user.id


def resolve_http_user(_db: Session) -> UUID:
    user = http_user.get()
    if user is None:
        raise PermissionError
    return user

from typing import Annotated

from fastapi import Depends, Request, WebSocket
from sqlalchemy.orm import Session

from apps.api.core.errors import AccessError
from apps.api.core.security import verify_token_hash
from apps.api.db.session import get_db
from apps.api.enums.access import AccessErrorCode, ClientType
from apps.api.services.access import AuthenticatedContext, resolve_session_token

SESSION_COOKIE_NAME = "cedar_session"
CSRF_COOKIE_NAME = "cedar_csrf"
CSRF_HEADER_NAME = "X-CSRF-Token"
UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


def get_current_auth(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
) -> AuthenticatedContext:
    auth_header = request.headers.get("Authorization")
    if auth_header:
        scheme, _, token = auth_header.partition(" ")
        if scheme.lower() != "bearer" or not token.strip():
            raise AccessError(401, AccessErrorCode.UNAUTHENTICATED, "Invalid authorization header")
        return resolve_session_token(db, token.strip(), expected_client_type=ClientType.CLI)

    cookie_token = request.cookies.get(SESSION_COOKIE_NAME)
    if not cookie_token:
        raise AccessError(401, AccessErrorCode.UNAUTHENTICATED, "Authentication required")

    auth = resolve_session_token(db, cookie_token, expected_client_type=ClientType.WEB)
    if request.method.upper() in UNSAFE_METHODS:
        csrf_header = request.headers.get(CSRF_HEADER_NAME)
        if not verify_token_hash(auth.csrf_token_hash, csrf_header):
            raise AccessError(403, AccessErrorCode.CSRF_FAILED, "Missing or invalid CSRF token")
    return auth


def require_platform_admin(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
) -> AuthenticatedContext:
    if not auth.user.is_platform_admin:
        raise AccessError(403, AccessErrorCode.PLATFORM_ADMIN_REQUIRED, "Platform admin permission required")
    return auth


def authenticate_websocket(websocket: WebSocket, db: Session) -> AuthenticatedContext:
    """Authenticate a WebSocket connection using Bearer header, ?token= query param, or Web session cookie."""
    auth_header = websocket.headers.get("authorization")
    if auth_header:
        scheme, _, token = auth_header.partition(" ")
        if scheme.lower() != "bearer" or not token.strip():
            raise AccessError(401, AccessErrorCode.UNAUTHENTICATED, "Invalid authorization header")
        return resolve_session_token(db, token.strip(), expected_client_type=ClientType.CLI)

    query_token = websocket.query_params.get("token")
    if query_token and query_token.strip():
        return resolve_session_token(db, query_token.strip(), expected_client_type=ClientType.CLI)

    cookie_token = websocket.cookies.get(SESSION_COOKIE_NAME)
    if not cookie_token:
        raise AccessError(401, AccessErrorCode.UNAUTHENTICATED, "Authentication required")
    return resolve_session_token(db, cookie_token, expected_client_type=ClientType.WEB)

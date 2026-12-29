from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.orm import Session

from apps.api.core.deps import CSRF_COOKIE_NAME, SESSION_COOKIE_NAME, get_current_auth
from apps.api.core.settings import get_settings
from apps.api.db.session import get_db
from apps.api.enums.access import ClientType
from apps.api.schemas.access import (
    AuthSessionResponse,
    LoginRequest,
    RedeemTokenRequest,
    SwitchWorkspaceRequest,
    UserProfile,
)
from apps.api.services.access import (
    AuthenticatedContext,
    get_session_summary,
    login_local_user,
    redeem_one_time_token,
    revoke_session,
    switch_active_workspace,
)

router = APIRouter(prefix="/auth", tags=["auth"])


def _with_web_features(request: Request, session: AuthSessionResponse) -> AuthSessionResponse:
    if session.client_type == ClientType.WEB:
        session.navigator_enabled = request.app.state.settings.navigator.enabled
    issuer = request.app.state.settings.mcp.builtin_issuer
    if issuer and session.client_type == ClientType.WEB:
        session.oauth_grants_url = issuer + "/oauth/grants"
    return session


def _should_use_secure_cookie(request: Request) -> bool:
    override = get_settings().auth.cookie_secure
    if override is not None:
        return override
    return request.url.scheme == "https"


@router.post("/login", response_model=AuthSessionResponse)
def post_login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Annotated[Session, Depends(get_db)],
) -> AuthSessionResponse:
    client_host = request.client.host if request.client else "unknown"
    rate_key = f"{client_host}:{payload.username.strip().lower()}"
    issued = login_local_user(
        db=db,
        username=payload.username,
        password=payload.password,
        client_type=payload.client_type,
        rate_limit_key=rate_key,
    )
    if payload.client_type == ClientType.WEB:
        secure = _should_use_secure_cookie(request)
        max_age = int(get_settings().auth.web_session_ttl.total_seconds())
        response.set_cookie(
            key=SESSION_COOKIE_NAME,
            value=issued.raw_token,
            httponly=True,
            secure=secure,
            samesite="lax",
            max_age=max_age,
            path="/",
        )
        if issued.raw_csrf_token:
            response.set_cookie(
                key=CSRF_COOKIE_NAME,
                value=issued.raw_csrf_token,
                httponly=False,
                secure=secure,
                samesite="lax",
                max_age=max_age,
                path="/",
            )
    return _with_web_features(request, issued.response)


@router.get("/session", response_model=AuthSessionResponse)
def get_auth_session(
    request: Request,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> AuthSessionResponse:
    return _with_web_features(request, get_session_summary(db, auth))


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def post_logout(
    response: Response,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    revoke_session(db, auth.session_id)
    if auth.client_type == ClientType.WEB:
        response.delete_cookie(SESSION_COOKIE_NAME, path="/")
        response.delete_cookie(CSRF_COOKIE_NAME, path="/")
    response.status_code = status.HTTP_204_NO_CONTENT
    return response


@router.post("/active-workspace", response_model=AuthSessionResponse)
def post_switch_workspace(
    request: Request,
    payload: SwitchWorkspaceRequest,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> AuthSessionResponse:
    return _with_web_features(request, switch_active_workspace(db, auth, payload.workspace_id))


@router.post("/redeem-token", response_model=UserProfile)
def post_redeem_token(
    payload: RedeemTokenRequest,
    db: Annotated[Session, Depends(get_db)],
) -> UserProfile:
    return redeem_one_time_token(db, raw_token=payload.token, new_password=payload.new_password)

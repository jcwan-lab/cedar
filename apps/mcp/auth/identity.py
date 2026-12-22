"""Identity for a single-user stdio process. Revalidate the session on every call."""

from uuid import UUID

from sqlalchemy.orm import Session

from apps.api.core.settings import get_settings
from apps.api.enums.access import ClientType
from apps.api.services.access import resolve_session_token


def resolve_stdio_user(db: Session) -> UUID:
    token = get_settings().mcp.session_token
    if not token:
        raise PermissionError("CEDAR MCP session required")
    auth = resolve_session_token(db, token, expected_client_type=ClientType.CLI)
    return auth.user.id

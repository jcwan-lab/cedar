"""Offline preflight. No ASGI app, database connection or listener."""

from apps.api.core.mcp_http import validate_mcp_http
from apps.api.core.settings import AppSettings
from apps.api.enums.mcp import MCPHttpMode


def main() -> None:
    try:
        settings = AppSettings.from_env()
        if settings.mcp.http_mode is not MCPHttpMode.REMOTE:
            raise ValueError("Set CEDAR_MCP_HTTP_MODE=remote to check remote settings")
        validate_mcp_http(settings)
    except ValueError as exc:
        raise SystemExit(str(exc)) from None
    print("Remote MCP configuration valid. Remote serving remains disabled.")


if __name__ == "__main__":
    main()

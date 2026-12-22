from mcp.server.stdio import stdio_server

from apps.api.core.settings import get_settings
from apps.mcp.auth.identity import resolve_stdio_user
from apps.mcp.server import create_server


async def run_stdio() -> None:
    if get_settings().database.echo:
        raise RuntimeError("Disable CEDAR_DB_ECHO to keep stdout reserved for MCP")
    server = create_server(resolve_stdio_user)
    async with stdio_server() as (reader, writer):
        await server.run(reader, writer, server.create_initialization_options())

"""Assemble the MCP protocol handlers without choosing a transport or identity."""

import asyncio
import logging
from typing import Any

from mcp.server import Server
from mcp.types import Tool
from sqlalchemy.orm import Session, sessionmaker

from apps.api.core.errors import CedarError
from apps.api.core.settings import CEDAR_VERSION
from apps.mcp.dependencies import ResolveUser
from apps.mcp.registry import Arguments, RegisteredTool, ToolInputError, ToolRegistry
from apps.mcp.tools import ENABLED_TOOLS

logger = logging.getLogger(__name__)


def create_server(
    resolve_user: ResolveUser,
    *,
    tools: tuple[RegisteredTool, ...] = ENABLED_TOOLS,
    sessions: sessionmaker[Session] | None = None,
) -> Server:
    server = Server("cedar", version=CEDAR_VERSION)
    registry = ToolRegistry(*tools)

    @server.list_tools()
    async def list_tools() -> list[Tool]:
        return registry.definitions()

    @server.call_tool(validate_input=False)
    async def call_tool(name: str, arguments: Arguments) -> dict[str, Any]:
        tool = registry.lookup(name)
        try:
            result = await asyncio.to_thread(tool.invoke, arguments, resolve_user, sessions)
            payload = result.model_dump(mode="json")
        except ToolInputError:
            raise
        except (PermissionError, CedarError) as exc:
            logger.info("%s denied (%s)", name, type(exc).__name__)
            raise ValueError("Authentication required or resource unavailable") from None
        except Exception as exc:
            # SDK forwards exception text to clients. Never forward SQL or connection details.
            logger.error("%s failed (%s)", name, type(exc).__name__)
            raise RuntimeError("CEDAR service unavailable") from None
        logger.info("%s completed", name)
        return payload

    return server

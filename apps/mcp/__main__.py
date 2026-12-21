import asyncio
import logging

from apps.mcp.transports.stdio import run_stdio


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)  # stderr only. stdout carries MCP messages.
    asyncio.run(run_stdio())

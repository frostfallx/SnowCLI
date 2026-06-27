"""SnowCLI MCP server bootstrap.

Starts the FastMCP server with all tools registered and the prompt HTTP server.
Exposes a ``main()`` entry point for ``python -m snowcli``.
"""

from __future__ import annotations

import logging
import sys

from mcp.server.fastmcp import FastMCP

from snowcli.config import get, get_int
from snowcli.interceptors.prompt_http_server import PromptHTTPServer
from snowcli.sessions.manager import SessionManager
from snowcli.tools.agent_tools import create_mcp_server


def _setup_logging() -> None:
    level_name = get("snowcli_log_level", "info")
    level = getattr(logging, level_name.upper(), logging.INFO)
    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)-8s %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        stream=sys.stderr,
    )
    # Silence the MCP SDK's own logger — we handle logging ourselves.
    # The SDK logs "Received exception from stream" at ERROR level for
    # harmless JSON parse errors (e.g. trailing newlines from clients).
    logging.getLogger("mcp.server.fastmcp").setLevel(logging.CRITICAL + 1)
    logging.getLogger("mcp.server.lowlevel.server").setLevel(logging.CRITICAL + 1)
    logging.getLogger("mcp.server.exception_handler").setLevel(logging.CRITICAL + 1)


# ── Programmatic API ───────────────────────────────────────────────

def create_server() -> FastMCP:
    """Create and return a configured MCP server (for programmatic use).

    Note: this does NOT start the prompt HTTP server. Use ``main()`` or
    ``_run_server()`` for the full stack with HTTP callbacks.
    """
    _setup_logging()
    return create_mcp_server()


# ── Entry point ────────────────────────────────────────────────────

async def _run_server() -> None:
    """Internal async entry point: starts prompt HTTP server + MCP stdio server."""
    session_manager = SessionManager()
    prompt_port = get_int("snowcli_http_prompt_port", 8765)
    prompt_server = PromptHTTPServer(session_manager, port=prompt_port)
    await prompt_server.start()

    try:
        mcp = create_mcp_server(log_level="WARNING")
        await mcp.run_stdio_async()
    finally:
        # Clean up all active sessions on server exit
        for sid in list(session_manager._sessions):
            try:
                await session_manager.cleanup_session(sid, force=True)
            except Exception:
                pass
        await prompt_server.stop()


def main() -> None:
    """Run the MCP server with stdio transport."""
    import asyncio

    try:
        asyncio.run(_run_server())
    except KeyboardInterrupt:
        pass

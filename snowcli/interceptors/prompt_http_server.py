"""HTTP server for Claude Code --permission-prompt-tool callbacks.

Claude Code can be configured to call an external HTTP endpoint for permission
prompts via `--permission-prompt-tool <url>`. This server receives those calls,
records the interaction as pending, and provides a mechanism to resolve it.

Resolution flow:
  1. Claude Code POSTs to /prompt with tool details
  2. Server creates an asyncio.Future, stores it in _resolutions
  3. Server records the interaction with the session manager (pausing the session)
  4. Server awaits the future (HTTP response is blocked)
  5. Parent agent calls send_decision via MCP tool
  6. resolve_interaction writes decision to stdin AND resolves the future
  7. HTTP response unblocks and sends the decision JSON to Claude Code
"""

from __future__ import annotations

import asyncio
import json
import logging
from dataclasses import dataclass, field
from typing import Any

import aiohttp
from aiohttp import web

from snowcli.interceptors.claude_code_interceptor import ClaudeCodeInterceptor
from snowcli.sessions.manager import SessionManager
from snowcli.sessions.models import InteractionRequest

logger = logging.getLogger(__name__)

# Timeout for hung interactions (seconds) — Claude Code won't wait forever
PROMPT_RESOLUTION_TIMEOUT = 60


@dataclass
class PromptResolution:
    """A pending HTTP callback resolution waiting for send_decision."""

    interaction_id: str
    session_id: str
    future: asyncio.Future[str | dict] = field(default_factory=asyncio.get_event_loop, repr=False)
    resolved: bool = False
    tool_name: str = ""


class PromptHTTPServer:
    """HTTP server that receives Claude Code permission prompt callbacks."""

    def __init__(self, session_manager: SessionManager, port: int = 8765) -> None:
        self.session_manager = session_manager
        self.port = port
        self.interceptor = ClaudeCodeInterceptor()
        self._app: web.Application | None = None
        self._runner: web.AppRunner | None = None
        self._site: web.TCPSite | None = None

        # interaction_id → PromptResolution
        self._resolutions: dict[str, PromptResolution] = {}

    async def start(self) -> None:
        """Start the HTTP server."""
        self._app = web.Application()
        self._app.router.add_post("/prompt", self._handle_prompt)
        self._app.router.add_post("/permission", self._handle_permission)

        self._runner = web.AppRunner(self._app)
        await self._runner.setup()
        self._site = web.TCPSite(self._runner, "127.0.0.1", self.port)
        await self._site.start()

        logger.info("Prompt HTTP server started on port %d", self.port)

    async def stop(self) -> None:
        """Stop the HTTP server."""
        # Cancel any still-pending resolutions
        for res in self._resolutions.values():
            if not res.future.done():
                res.future.set_exception(asyncio.TimeoutError("Server stopping"))
        self._resolutions.clear()

        if self._runner:
            await self._runner.cleanup()
            logger.info("Prompt HTTP server stopped")

    async def _handle_prompt(self, request: web.Request) -> web.Response:
        """Handle Claude Code permission prompt callback.

        Records the interaction, creates a resolution future, and awaits it
        to block the HTTP response until send_decision resolves it.
        """
        try:
            data = await request.json()
        except json.JSONDecodeError:
            return web.Response(
                status=400,
                text=json.dumps({"error": "invalid JSON"}),
            )

        session_id = data.get("session_id", "")
        callback_data = {
            "tool_name": data.get("tool_name", data.get("tool", "unknown")),
            "input": data.get("input", data.get("tool_input", {})),
            "prompt": data.get("prompt", data.get("question", None)),
            "options": data.get("options", None),
        }

        try:
            interaction = await self.interceptor.process_http_callback(callback_data)

            # Record the interaction with the session
            await self.session_manager.record_interaction(session_id, interaction)

            logger.info(
                "Received prompt callback for session %s: %s",
                session_id[:8],
                interaction.question_text or interaction.tool_name,
            )

            # Create a resolution future and store it
            loop = asyncio.get_event_loop()
            future: asyncio.Future[str | dict] = loop.create_future()
            resolution = PromptResolution(
                interaction_id=interaction.interaction_id,
                session_id=session_id,
                future=future,
                tool_name=interaction.tool_name or "unknown",
            )
            self._resolutions[interaction.interaction_id] = resolution

            # Block until send_decision resolves the future
            try:
                result = await asyncio.wait_for(future, timeout=PROMPT_RESOLUTION_TIMEOUT)
            except asyncio.TimeoutError:
                logger.warning(
                    "Prompt resolution timeout for interaction %s",
                    interaction.interaction_id[:8],
                )
                result = {"decision": "deny", "reason": "timeout"}

            # Clean up the resolution
            self._resolutions.pop(interaction.interaction_id, None)

            # Respond to Claude Code with the decision
            return web.json_response({
                "status": "resolved",
                "interaction_id": interaction.interaction_id,
                "decision": result,
            })

        except Exception as exc:
            logger.error("Error handling prompt callback: %s", exc)
            return web.json_response(
                {"error": str(exc)},
                status=500,
            )

    async def _handle_permission(self, request: web.Request) -> web.Response:
        """Alternative endpoint for permission callbacks.

        Handles the older permission callback format.
        """
        try:
            data = await request.json()
        except json.JSONDecodeError:
            return web.Response(status=400, text="invalid JSON")

        # Delegate to the same handler
        data["tool_name"] = data.get("tool", data.get("tool_name", "unknown"))
        return await self._handle_prompt(request)

    def resolve_prompt(self, interaction_id: str, result: str | dict) -> None:
        """Resolve a pending prompt callback from resolve_interaction."""
        res = self._resolutions.get(interaction_id)
        if res and not res.future.done():
            res.future.set_result(result)
            res.resolved = True
            logger.info("Resolved prompt %s: %s", interaction_id[:8], result)
        elif res:
            logger.debug("Prompt %s already resolved, ignoring", interaction_id[:8])

    def get_resolutions(self) -> dict[str, PromptResolution]:
        """Return pending resolutions for testing/debugging."""
        return dict(self._resolutions)

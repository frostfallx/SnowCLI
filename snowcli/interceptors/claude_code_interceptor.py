"""Claude Code stream-json output parser.

Claude Code with --output-format stream-json emits newline-delimited JSON events.
We parse these to detect tool requests and permission prompts.

Event types of interest:
- turn/start — new agentic turn begins
- turn/end — turn completed
- assistant/message — LLM response messages
- assistant/tool — tool execution requests

For permission prompts via --permission-prompt-tool, Claude Code calls the
configured HTTP endpoint rather than pausing stdin, so interception is handled
by the prompt_http_server instead of output parsing.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime
from typing import Any

from snowcli.interceptors.base import InteractionInterceptor
from snowcli.sessions.models import InteractionRequest, InteractionType

logger = logging.getLogger(__name__)

# Patterns that indicate Claude Code is pausing for user input
_PAUSE_PATTERNS = [
    "permission",
    "approve",
    "confirm",
    "allow",
    "tool request",
]


class ClaudeCodeInterceptor(InteractionInterceptor):
    """Parses Claude Code stream-json output for interaction requests."""

    @property
    def agent_type(self) -> str:
        return "claude_code"

    # ── Output parsing ─────────────────────────────────────────────

    async def parse_output(self, output: str) -> list[InteractionRequest]:
        """Parse raw output and extract interaction requests."""
        requests: list[InteractionRequest] = []

        # Process each line as a potential JSON event
        for line in output.split("\n"):
            line = line.strip()
            if not line:
                continue

            event = self._parse_event_line(line)
            if event and self._is_interaction_event(event):
                request = self._event_to_interaction(event)
                if request:
                    requests.append(request)

        return requests

    def _parse_event_line(self, line: str) -> dict[str, Any] | None:
        """Parse a stream-json event line. Returns None if not JSON."""
        try:
            return json.loads(line)
        except (json.JSONDecodeError, ValueError):
            return None

    def _is_interaction_event(self, event: dict[str, Any]) -> bool:
        """Determine if an event represents an interaction request."""
        event_type = event.get("type", "")

        # Tool use events may require approval
        if event_type in ("assistant/tool", "assistant/message"):
            content = json.dumps(event)
            for pattern in _PAUSE_PATTERNS:
                if pattern in content.lower():
                    return True

        return False

    def _event_to_interaction(
        self, event: dict[str, Any]
    ) -> InteractionRequest | None:
        """Convert a Claude Code event to an InteractionRequest."""
        event_type = event.get("type", "")
        tool_name = None
        tool_input = None
        question_text = None

        if event_type == "assistant/tool":
            tool_name = event.get("tool", event.get("name", "unknown"))
            tool_input = event.get("input", {})
            question_text = f"Agent wants to use tool: {tool_name}"
        else:
            content = event.get("content", "")
            if isinstance(content, list):
                for item in content:
                    if isinstance(item, dict):
                        text = item.get("text", "")
                        if text:
                            question_text = text
                            break
            elif isinstance(content, str):
                question_text = content

        return InteractionRequest(
            question_text=question_text,
            tool_name=tool_name,
            tool_input=tool_input,
            interaction_type=InteractionType.TOOL_APPROVAL,
            metadata={"raw_event": event, "source": "stream_json"},
        )

    # ── HTTP callback processing ───────────────────────────────────

    async def process_http_callback(
        self, callback_data: dict[str, Any]
    ) -> InteractionRequest:
        """Process a --permission-prompt-tool HTTP callback from Claude Code.

        Claude Code sends a POST to the configured endpoint with tool details.
        """
        tool_name = callback_data.get("tool_name", callback_data.get("tool", "unknown"))
        tool_input = callback_data.get("input", callback_data.get("tool_input", {}))
        prompt_text = callback_data.get("prompt", callback_data.get("question", None))
        options = callback_data.get("options", None)

        return InteractionRequest(
            interaction_type=InteractionType.TOOL_APPROVAL,
            tool_name=tool_name,
            tool_input=tool_input if isinstance(tool_input, dict) else {"raw": str(tool_input)},
            question_text=prompt_text,
            options=options,
            metadata={
                "raw_callback": callback_data,
                "source": "http_callback",
            },
        )

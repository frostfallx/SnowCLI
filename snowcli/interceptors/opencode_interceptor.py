"""OpenCode output parser.

OpenCode runs in non-interactive mode (-p flag). It may still emit
permission prompts or tool approval requests that need to be intercepted.
"""

from __future__ import annotations

import logging
from typing import Any

from snowcli.interceptors.base import InteractionInterceptor
from snowcli.sessions.models import InteractionRequest, InteractionType

logger = logging.getLogger(__name__)

# Patterns indicating OpenCode is requesting user input
_PAUSE_PATTERNS = [
    "permission",
    "approve",
    "confirm",
    "allow",
    "proceed",
    "continue",
    "tool request",
    "run command",
]


class OpenCodeInterceptor(InteractionInterceptor):
    """Parses OpenCode output for interaction requests."""

    @property
    def agent_type(self) -> str:
        return "opencode"

    async def parse_output(self, output: str) -> list[InteractionRequest]:
        """Parse raw output and extract interaction requests."""
        requests: list[InteractionRequest] = []

        for line in output.split("\n"):
            line = line.strip()
            if not line:
                continue

            if self._is_interaction_line(line):
                request = InteractionRequest(
                    interaction_type=InteractionType.TOOL_APPROVAL,
                    question_text=line,
                    metadata={"source": "output_scan"},
                )
                requests.append(request)

        return requests

    def _is_interaction_line(self, line: str) -> bool:
        """Check if a line indicates a pending interaction."""
        lower = line.lower()
        return any(pattern in lower for pattern in _PAUSE_PATTERNS)

    async def process_http_callback(
        self, callback_data: dict[str, Any]
    ) -> InteractionRequest:
        """Process an HTTP callback (generic for OpenCode)."""
        tool_name = callback_data.get("tool_name", callback_data.get("tool", "unknown"))
        tool_input = callback_data.get("input", callback_data.get("tool_input", {}))
        prompt_text = callback_data.get("prompt", callback_data.get("question", None))

        return InteractionRequest(
            interaction_type=InteractionType.TOOL_APPROVAL,
            tool_name=tool_name,
            tool_input=tool_input if isinstance(tool_input, dict) else {"raw": str(tool_input)},
            question_text=prompt_text,
            metadata={"raw_callback": callback_data, "source": "http_callback"},
        )

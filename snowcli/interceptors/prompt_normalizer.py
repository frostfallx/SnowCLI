"""Prompt normalizer — ensures all interceptors produce a unified InteractionRequest."""

from __future__ import annotations

import logging
from typing import Any

from snowcli.sessions.models import InteractionRequest

logger = logging.getLogger(__name__)


def normalize_interactions(
    requests: list[InteractionRequest],
    session_id: str,
    agent_type: str,
) -> list[InteractionRequest]:
    """Post-process a list of interaction requests to ensure they have consistent session_id and agent_type.

    Some interceptors may create requests without these fields populated.
    """
    for req in requests:
        req.session_id = session_id
        req.agent_type = agent_type
    return requests


def extract_tool_name_from_input(
    tool_input: dict[str, Any] | None, default: str = "unknown"
) -> str:
    """Try to extract a human-readable tool name from raw tool_input."""
    if not tool_input:
        return default
    for key in ("command", "cmd", "tool", "name", "tool_name", "method"):
        if key in tool_input:
            return str(tool_input[key])
    return default

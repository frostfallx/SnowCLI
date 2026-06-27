"""Agent type registry: maps type strings to implementation classes."""

from __future__ import annotations

import logging
from typing import Any

from snowcli.agents.base import AgentProtocol

# Import implementations here (avoid circular imports)
from snowcli.agents.claude_code import ClaudeCodeAgent  # noqa: F401
from snowcli.agents.codex_cli import CodexCLI  # noqa: F401
from snowcli.agents.opencode import OpenCodeAgent  # noqa: F401

# Registry mapping type strings to class constructors
_AGENT_REGISTRY: dict[str, type[AgentProtocol]] = {
    "claude_code": ClaudeCodeAgent,
    "opencode": OpenCodeAgent,
    "codex_cli": CodexCLI,
}

# Human-readable agent info
_AGENT_INFO: dict[str, dict[str, Any]] = {
    "claude_code": {
        "type": "claude_code",
        "name": "Claude Code",
        "binary_name": "claude",
        "description": "Anthropic's Claude Code CLI with stream-json output and HTTP permission callbacks",
        "requires_env": ["ANTHROPIC_API_KEY"],
    },
    "opencode": {
        "type": "opencode",
        "name": "OpenCode",
        "binary_name": "opencode",
        "description": "OpenCode coding agent CLI",
        "requires_env": [],
    },
    "codex_cli": {
        "type": "codex_cli",
        "name": "Codex CLI",
        "binary_name": "codex",
        "description": "OpenAI's Codex CLI for autonomous coding",
        "requires_env": [],
    },
}


logger = logging.getLogger(__name__)


def get_agent_class(agent_type: str) -> type[AgentProtocol]:
    """Return the AgentProtocol subclass for *agent_type*."""
    cls = _AGENT_REGISTRY.get(agent_type)
    if cls is None:
        raise ValueError(
            f"Unknown agent type: {agent_type}. "
            f"Available types: {', '.join(_AGENT_REGISTRY.keys())}"
        )
    return cls


def get_agent_info(agent_type: str) -> dict[str, Any]:
    """Return human-readable info about an agent type."""
    info = _AGENT_INFO.get(agent_type)
    if info is None:
        raise ValueError(f"Unknown agent type: {agent_type}")
    return info


def list_available_agents() -> list[dict[str, Any]]:
    """Return info for all registered agent types."""
    return list(_AGENT_INFO.values())


# ── Interceptor registry ──────────────────────────────────────────

def get_interceptor(agent_type: str):
    """Return the appropriate InteractionInterceptor for *agent_type*."""
    if agent_type == "claude_code":
        from snowcli.interceptors.claude_code_interceptor import ClaudeCodeInterceptor
        return ClaudeCodeInterceptor()
    elif agent_type == "opencode":
        from snowcli.interceptors.opencode_interceptor import OpenCodeInterceptor
        return OpenCodeInterceptor()
    elif agent_type == "codex_cli":
        from snowcli.interceptors.codex_interceptor import CodexInterceptor
        return CodexInterceptor()
    else:
        logger.warning(
            "No interceptor registered for unknown agent type '%s'; "
            "interactions will not be parsed.", agent_type
        )
        return None

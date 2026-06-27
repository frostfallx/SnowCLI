"""Tests for agent registry."""

import pytest
from snowcli.agents.registry import (
    get_agent_class,
    get_agent_info,
    list_available_agents,
)


class TestAgentRegistry:
    def test_list_available_agents(self):
        agents = list_available_agents()
        types = {a["type"] for a in agents}
        assert types == {"claude_code", "opencode", "codex_cli"}
        assert len(agents) == 3

    def test_get_agent_info(self):
        info = get_agent_info("claude_code")
        assert info["binary_name"] == "claude"
        assert info["name"] == "Claude Code"
        assert "ANTHROPIC_API_KEY" in info["requires_env"]

    def test_get_agent_class(self):
        cls = get_agent_class("claude_code")
        instance = cls()
        assert instance.agent_type == "claude_code"
        assert instance.binary_name == "claude"

    def test_unknown_agent_type(self):
        with pytest.raises(ValueError, match="Unknown agent type"):
            get_agent_class("nonexistent")

    def test_unknown_agent_info(self):
        with pytest.raises(ValueError, match="Unknown agent type"):
            get_agent_info("nonexistent")

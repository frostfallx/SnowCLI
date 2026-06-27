"""Tests for prompt_normalizer — unified InteractionRequest post-processing."""

import pytest

from snowcli.interceptors.prompt_normalizer import (
    extract_tool_name_from_input,
    normalize_interactions,
)
from snowcli.sessions.models import InteractionRequest, InteractionType


class TestNormalizeInteractions:
    """Test normalize_interactions helper."""

    def test_sets_session_id(self):
        req = InteractionRequest(
            interaction_type=InteractionType.TOOL_APPROVAL,
            question_text="test",
        )
        req.session_id = ""  # clear default
        result = normalize_interactions([req], "sess-001", "test_agent")
        assert result[0].session_id == "sess-001"

    def test_sets_agent_type(self):
        req = InteractionRequest(
            interaction_type=InteractionType.TOOL_APPROVAL,
            question_text="test",
        )
        req.agent_type = ""
        result = normalize_interactions([req], "sess-001", "test_agent")
        assert result[0].agent_type == "test_agent"

    def test_leaves_existing_fields_alone(self):
        req = InteractionRequest(
            interaction_type=InteractionType.TOOL_APPROVAL,
            tool_name="Bash",
            question_text="test",
            session_id="sess-001",
            agent_type="claude_code",
        )
        result = normalize_interactions([req], "sess-001", "claude_code")
        assert result[0].tool_name == "Bash"
        assert result[0].question_text == "test"

    def test_handles_empty_list(self):
        result = normalize_interactions([], "sess", "agent")
        assert result == []

    def test_handles_multiple_requests(self):
        reqs = [
            InteractionRequest(interaction_type=InteractionType.TOOL_APPROVAL),
            InteractionRequest(interaction_type=InteractionType.ASK_USER_QUESTION),
        ]
        result = normalize_interactions(reqs, "sess-001", "test_agent")
        assert len(result) == 2
        assert all(r.session_id == "sess-001" for r in result)
        assert all(r.agent_type == "test_agent" for r in result)


class TestExtractToolNameFromInput:
    """Test extract_tool_name_from_input helper."""

    def test_from_command_key(self):
        assert extract_tool_name_from_input({"command": "ls -la"}) == "ls -la"

    def test_from_cmd_key(self):
        assert extract_tool_name_from_input({"cmd": "pwd"}) == "pwd"

    def test_from_tool_key(self):
        assert extract_tool_name_from_input({"tool": "Write"}) == "Write"

    def test_from_name_key(self):
        assert extract_tool_name_from_input({"name": "Bash"}) == "Bash"

    def test_from_tool_name_key(self):
        assert extract_tool_name_from_input({"tool_name": "Edit"}) == "Edit"

    def test_from_method_key(self):
        assert extract_tool_name_from_input({"method": "GET"}) == "GET"

    def test_first_matching_key_wins(self):
        """When multiple keys present, returns the first found in priority order."""
        result = extract_tool_name_from_input({
            "command": "ls",
            "name": "Bash",
        })
        assert result == "ls"  # 'command' comes before 'name' in key order

    def test_none_input_returns_default(self):
        assert extract_tool_name_from_input(None) == "unknown"

    def test_empty_dict_returns_default(self):
        assert extract_tool_name_from_input({}) == "unknown"

    def test_unrecognized_key_returns_default(self):
        assert extract_tool_name_from_input({"foo": "bar"}) == "unknown"

    def test_non_string_value_converted(self):
        """Numeric values are converted to string."""
        assert extract_tool_name_from_input({"name": 42}) == "42"

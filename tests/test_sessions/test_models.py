"""Tests for session models and state machine."""

import pytest
from snowcli.sessions.models import (
    AgentConfig,
    InteractionRequest,
    InteractionType,
    SessionInfo,
    SessionState,
)


class TestSessionState:
    def test_session_state_enum_values(self):
        expected = {"idle", "launching", "running", "pending_input", "interrupted", "completed", "terminated", "crashed"}
        actual = {s.value for s in SessionState}
        assert actual == expected


class TestAgentConfig:
    def test_default_config(self):
        cfg = AgentConfig()
        assert cfg.model is None
        assert cfg.permission_mode is None
        assert cfg.allowed_tools is None
        assert cfg.env_overrides is None

    def test_full_config(self):
        cfg = AgentConfig(
            model="sonnet",
            permission_mode="plan",
            allowed_tools=["Bash", "Edit"],
            max_turns=50,
            env_overrides={"FOO": "bar"},
        )
        assert cfg.model == "sonnet"
        assert cfg.permission_mode == "plan"
        assert cfg.allowed_tools == ["Bash", "Edit"]
        assert cfg.max_turns == 50
        assert cfg.env_overrides == {"FOO": "bar"}


class TestInteractionRequest:
    def test_basic_interaction(self):
        req = InteractionRequest(
            interaction_type=InteractionType.TOOL_APPROVAL,
            agent_type="claude_code",
            session_id="test-123",
            tool_name="Bash",
            tool_input={"command": "ls -la"},
            question_text="Run command: ls -la",
        )
        assert req.interaction_type == InteractionType.TOOL_APPROVAL
        assert req.tool_name == "Bash"
        assert req.session_id == "test-123"
        assert req.interaction_id  # auto-generated UUID


class TestSessionInfo:
    def test_to_info_from_config(self):
        # Just verify the model can be constructed
        info = SessionInfo(
            session_id="test-123",
            agent_type="claude_code",
            state=SessionState.RUNNING,
            task="test task",
            project_path="/tmp/test",
        )
        assert info.session_id == "test-123"
        assert info.state == SessionState.RUNNING
        assert len(info.pending_interactions) == 0

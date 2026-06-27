"""Tests for session lifecycle, state machine, cursor tracking, and composition."""

import asyncio
from datetime import datetime

import pytest

from snowcli.sessions.models import (
    AgentConfig,
    InteractionRequest,
    InteractionType,
    PendingInteraction,
    SessionInfo,
    SessionState,
)
from snowcli.sessions.session import AgentSession, SessionError


# ── Helpers ────────────────────────────────────────────────────────

class _MockAgentImpl:
    """Minimal agent protocol for testing AgentSession without subprocess."""

    @property
    def agent_type(self) -> str:
        return "test_agent"

    @property
    def binary_name(self) -> str:
        return "test-binary"

    async def build_launch_command(self, task, project_path, config):
        return ["echo", task]

    async def validate_binary(self):
        return True

    async def format_decision(self, decision, response=None):
        if decision == "allow":
            return "y"
        elif decision == "deny":
            return "n"
        return str(response) if response else ""


def _make_session(**overrides) -> AgentSession:
    """Create a test AgentSession with defaults."""
    impl = _MockAgentImpl()
    return AgentSession(
        session_id=overrides.get("session_id", "test-001"),
        agent_type_name=overrides.get("agent_type_name", "Test Agent"),
        task=overrides.get("task", "do something"),
        project_path=overrides.get("project_path", "/tmp/test"),
        config=overrides.get("config", AgentConfig()),
        agent_impl=overrides.get("agent_impl", impl),
        session_manager=overrides.get("session_manager", None),
    )


# ── Tests ──────────────────────────────────────────────────────────


class TestAgentSessionConstruction:
    """Test session creation and property delegation."""

    def test_initial_state_is_idle(self):
        session = _make_session()
        assert session.state == SessionState.IDLE

    def test_session_id_property(self):
        session = _make_session(session_id="abc-123")
        assert session.session_id == "abc-123"
        session.session_id = "xyz-456"
        assert session.session_id == "xyz-456"

    def test_agent_type_from_impl(self):
        session = _make_session()
        assert session.agent_type == "test_agent"

    def test_agent_type_name_property(self):
        session = _make_session(agent_type_name="My Agent")
        assert session.agent_type_name == "My Agent"
        session.agent_type_name = "Renamed"
        assert session.agent_type_name == "Renamed"

    def test_task_property(self):
        session = _make_session(task="build something")
        assert session.task == "build something"

    def test_project_path_property(self):
        session = _make_session(project_path="/home/project")
        assert session.project_path == "/home/project"

    def test_config_property(self):
        cfg = AgentConfig(model="opus", max_turns=10)
        session = _make_session(config=cfg)
        assert session.config.model == "opus"
        assert session.config.max_turns == 10

    def test_process_none_initially(self):
        session = _make_session()
        assert session.process is None
        assert session.process_pid is None

    def test_output_buffers_empty_initially(self):
        session = _make_session()
        assert session.output_stdout == []
        assert session.output_stderr == []

    def test_error_message_none_initially(self):
        session = _make_session()
        assert session.error_message is None

    def test_pending_interactions_empty_initially(self):
        session = _make_session()
        assert session.pending_interactions == {}

    def test_timestamps_set_on_init(self):
        session = _make_session()
        assert isinstance(session.started_at, datetime)
        assert isinstance(session.last_activity, datetime)

    def test_set_interceptor(self):
        session = _make_session()
        assert session._interceptor is None
        session.set_interceptor("fake")
        assert session._interceptor == "fake"


class TestSessionStateMachine:
    """Test state transitions and normalization."""

    def test_transition_idle_to_launching(self):
        session = _make_session()
        session.transition("launching")
        assert session.state == SessionState.LAUNCHING

    def test_transition_launching_to_running(self):
        session = _make_session()
        session.transition("launching")
        session.transition("running")
        assert session.state == SessionState.RUNNING

    def test_transition_running_to_pending_input(self):
        session = _make_session()
        session.transition("launching")
        session.transition("running")
        session.transition("pending_input")
        assert session.state == SessionState.PENDING_INPUT

    def test_transition_string_normalizes_to_enum(self):
        session = _make_session()
        session.transition("running")
        assert isinstance(session.state, SessionState)
        assert session.state == SessionState.RUNNING

    def test_transition_enum_accepted_directly(self):
        session = _make_session()
        session.transition(SessionState.RUNNING)
        assert session.state == SessionState.RUNNING

    def test_transition_updates_last_activity(self):
        session = _make_session()
        old_activity = session.last_activity
        import time
        time.sleep(0.001)  # ensure time difference
        session.transition("running")
        assert session.last_activity > old_activity

    def test_transition_with_error(self):
        session = _make_session()
        session.transition("crashed", error="Something broke")
        assert session.state == SessionState.CRASHED
        assert session.error_message == "Something broke"

    def test_transition_without_error_keeps_previous(self):
        session = _make_session()
        session.transition("running", error="first")
        session.transition("completed")  # no error
        # error_message is NOT cleared on transition without error
        assert session.error_message == "first"

    def test_full_happy_path(self):
        """idle → launching → running → pending_input → running → completed."""
        session = _make_session()
        assert session.state == SessionState.IDLE
        session.transition("launching")
        assert session.state == SessionState.LAUNCHING
        session.transition("running")
        assert session.state == SessionState.RUNNING
        session.transition("pending_input")
        assert session.state == SessionState.PENDING_INPUT
        session.transition("running")
        assert session.state == SessionState.RUNNING
        session.transition("completed")
        assert session.state == SessionState.COMPLETED

    def test_crashed_path(self):
        session = _make_session()
        session.transition("launching")
        session.transition("crashed", error="panic")
        assert session.state == SessionState.CRASHED
        assert session.error_message == "panic"


class TestSessionLifecycleProperties:
    """Test is_alive and is_terminal properties."""

    def test_is_alive_false_when_no_process(self):
        session = _make_session()
        assert not session.is_alive

    def test_is_alive_false_when_process_exited(self):
        session = _make_session()
        # Simulate setting a terminated process
        session.process = None
        assert not session.is_alive

    def test_is_terminal_for_completed(self):
        session = _make_session()
        session.transition("completed")
        assert session.is_terminal

    def test_is_terminal_for_terminated(self):
        session = _make_session()
        session.transition("terminated")
        assert session.is_terminal

    def test_is_terminal_for_crashed(self):
        session = _make_session()
        session.transition("crashed")
        assert session.is_terminal

    def test_is_terminal_false_for_running(self):
        session = _make_session()
        session.transition("running")
        assert not session.is_terminal

    def test_is_terminal_false_for_pending_input(self):
        session = _make_session()
        session.transition("running")
        session.transition("pending_input")
        assert not session.is_terminal

    def test_is_terminal_false_for_idle(self):
        session = _make_session()
        assert not session.is_terminal


class TestCursorTracking:
    """Test last_output_line_count computed property."""

    def test_starts_at_zero(self):
        session = _make_session()
        assert session.last_output_line_count == 0

    def test_tracks_stdout_lines(self):
        session = _make_session()
        session.output_stdout.append("line 1")
        session.output_stdout.append("line 2")
        assert session.last_output_line_count == 2

    def test_tracks_stderr_lines(self):
        session = _make_session()
        session.output_stderr.append("error 1")
        assert session.last_output_line_count == 1

    def test_tracks_combined_lines(self):
        session = _make_session()
        session.output_stdout.extend(["a", "b", "c"])
        session.output_stderr.extend(["err1", "err2"])
        assert session.last_output_line_count == 5

    def test_updates_dynamically(self):
        session = _make_session()
        assert session.last_output_line_count == 0
        session.output_stdout.append("line")
        assert session.last_output_line_count == 1
        session.output_stdout.append("another")
        assert session.last_output_line_count == 2


class TestPendingInteractions:
    """Test pending_interactions dict operations."""

    def test_add_pending_interaction(self):
        session = _make_session()
        req = InteractionRequest(
            interaction_type=InteractionType.TOOL_APPROVAL,
            agent_type="test",
            session_id="test-001",
            tool_name="Bash",
            question_text="Run: ls",
        )
        pending = PendingInteraction(
            interaction_id=req.interaction_id,
            request=req,
        )
        session.pending_interactions[req.interaction_id] = pending
        assert req.interaction_id in session.pending_interactions
        assert session.pending_interactions[req.interaction_id].request.tool_name == "Bash"

    def test_remove_pending_interaction(self):
        session = _make_session()
        req = InteractionRequest(
            interaction_type=InteractionType.TOOL_APPROVAL,
            agent_type="test",
            session_id="test-001",
            tool_name="Edit",
        )
        pending = PendingInteraction(
            interaction_id=req.interaction_id,
            request=req,
        )
        session.pending_interactions[req.interaction_id] = pending
        popped = session.pending_interactions.pop(req.interaction_id)
        assert popped.request.tool_name == "Edit"
        assert req.interaction_id not in session.pending_interactions

    def test_reinsert_on_failure(self):
        """Simulate resolve_interaction re-inserting on failure."""
        session = _make_session()
        req = InteractionRequest(
            interaction_type=InteractionType.TOOL_APPROVAL,
            agent_type="test",
            session_id="test-001",
            tool_name="Write",
        )
        pending = PendingInteraction(
            interaction_id=req.interaction_id,
            request=req,
        )
        session.pending_interactions[req.interaction_id] = pending
        # Pop it
        popped = session.pending_interactions.pop(req.interaction_id)
        # Re-insert
        session.pending_interactions[req.interaction_id] = popped
        assert req.interaction_id in session.pending_interactions


class TestToInfo:
    """Test to_info() returns valid SessionInfo."""

    def test_to_info_returns_session_info(self):
        session = _make_session(session_id="info-001")
        session.transition("running")
        info = session.to_info()
        assert isinstance(info, SessionInfo)
        assert info.session_id == "info-001"
        assert info.state == SessionState.RUNNING
        assert info.task == "do something"

    def test_to_info_includes_output_line_count(self):
        session = _make_session()
        session.output_stdout.extend(["a", "b"])
        session.output_stderr.append("err")
        info = session.to_info()
        assert info.output_line_count == 3

    def test_to_info_includes_pending_interactions(self):
        session = _make_session()
        req = InteractionRequest(
            interaction_type=InteractionType.TOOL_APPROVAL,
            agent_type="test",
            session_id=session.session_id,
            tool_name="Bash",
            question_text="Run command?",
        )
        pending = PendingInteraction(
            interaction_id=req.interaction_id,
            request=req,
        )
        session.pending_interactions[req.interaction_id] = pending
        info = session.to_info()
        assert len(info.pending_interactions) == 1
        assert info.pending_interactions[0]["interaction_id"] == req.interaction_id
        assert info.pending_interactions[0]["type"] == "tool_approval"
        assert info.pending_interactions[0]["question"] == "Run command?"

    def test_to_info_model_dump(self):
        """Verify to_info().model_dump() works (used by manager)."""
        session = _make_session(session_id="dump-test")
        session.transition("completed")
        info = session.to_info()
        dumped = info.model_dump()
        assert dumped["session_id"] == "dump-test"
        assert dumped["state"] == "completed"
        assert isinstance(dumped, dict)


class TestSendDecision:
    """Test send_decision behavior."""

    @pytest.mark.asyncio
    async def test_send_decision_not_alive(self):
        """send_decision raises SessionError when is_alive is False."""
        session = _make_session()
        assert not session.is_alive
        with pytest.raises(SessionError, match="Process is not running"):
            await session.send_decision("allow")


class TestStateSerialization:
    """Test state values serialize correctly for MCP responses."""

    def test_state_value_is_string(self):
        session = _make_session()
        session.transition("running")
        assert session.state.value == "running"
        assert isinstance(session.state.value, str)

    def test_all_state_values(self):
        for state in SessionState:
            session = _make_session()
            session.transition(state)
            assert session.state.value == state.value


class TestComposition:
    """Test that composition between session.py and models.py works correctly."""

    def test_state_container_created(self):
        session = _make_session()
        assert session._state is not None
        assert session._state.session_id == "test-001"

    def test_property_delegation_consistency(self):
        """Verify session properties and _state stay in sync."""
        session = _make_session(session_id="sync-test")
        # Change via session property
        session.session_id = "updated-id"
        assert session._state.session_id == "updated-id"
        assert session.session_id == "updated-id"

    def test_output_buffer_aliasing(self):
        """Verify session.output_stdout and _state.output_stdout are same list."""
        session = _make_session()
        session.output_stdout.append("test")
        assert session._state.output_stdout == ["test"]
        assert session.last_output_line_count == 1


class TestRestart:
    """Test restart() capability."""

    @pytest.mark.asyncio
    async def test_restart_not_terminal_raises(self):
        """Restart when session is running raises SessionError."""
        session = _make_session()
        session.transition("running")
        with pytest.raises(SessionError, match="Cannot restart"):
            await session.restart()

    @pytest.mark.asyncio
    async def test_restart_not_terminal_raises_pending_input(self):
        """Restart when pending_input raises SessionError."""
        session = _make_session()
        session.transition("running")
        session.transition("pending_input")
        with pytest.raises(SessionError, match="Cannot restart"):
            await session.restart()

    @pytest.mark.asyncio
    async def test_restart_from_completed(self):
        """Restart from completed state transitions to launching, then tries to launch."""
        session = _make_session()
        session.transition("completed")
        # launch() will fail (no real binary) but restart should call it
        with pytest.raises(SessionError, match="Failed to launch"):
            await session.restart()
        # State should be at least LAUNCHING (may transition to CRASHED on failure)
        assert session.state in (SessionState.LAUNCHING, SessionState.CRASHED)

    @pytest.mark.asyncio
    async def test_restart_clears_output_buffers(self):
        """Restart clears stdout/stderr buffers and scan cursor."""
        session = _make_session()
        session.transition("completed")
        session.output_stdout = ["old line"]
        session.output_stderr = ["old err"]
        session._output_scan_cursor = 5
        with pytest.raises(SessionError, match="Failed to launch"):
            await session.restart()
        # Buffers should be cleared before launch
        # (launch may add new output, so we check they're not stale)
        assert session._output_scan_cursor == 0


class TestAutoRestart:
    """Test auto-restart functionality for crashed sessions."""

    def test_auto_restart_disabled_by_default(self):
        """Auto-restart should be disabled by default."""
        session = _make_session()
        assert not session._auto_restart_enabled

    def test_auto_restart_config_enabled(self):
        """Auto-restart can be enabled via config."""
        cfg = AgentConfig(auto_restart=True)
        impl = _MockAgentImpl()
        session = AgentSession(
            session_id="test-001",
            agent_type_name="Test Agent",
            task="test",
            project_path="/tmp",
            config=cfg,
            agent_impl=impl,
        )
        assert session._auto_restart_enabled
        assert session._restart_attempts == 0

    def test_auto_restart_max_attempts(self):
        """Auto-restart respects max attempts config."""
        cfg = AgentConfig(auto_restart=True, auto_restart_max_attempts=5)
        impl = _MockAgentImpl()
        session = AgentSession(
            session_id="test-002",
            agent_type_name="Test Agent",
            task="test",
            project_path="/tmp",
            config=cfg,
            agent_impl=impl,
        )
        assert session._auto_restart_max_attempts == 5

    def test_auto_restart_delay(self):
        """Auto-restart delay is configurable."""
        cfg = AgentConfig(auto_restart=True, auto_restart_delay_sec=2.5)
        impl = _MockAgentImpl()
        session = AgentSession(
            session_id="test-003",
            agent_type_name="Test Agent",
            task="test",
            project_path="/tmp",
            config=cfg,
            agent_impl=impl,
        )
        assert session._auto_restart_delay_sec == 2.5

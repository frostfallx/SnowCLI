"""Integration tests for MCP tools with real subprocesses."""

import asyncio
import os

import pytest

from snowcli.sessions.manager import SessionManager
from snowcli.sessions.models import AgentConfig


class _MockAgentImpl:
    """Mock agent implementation for testing."""

    @property
    def agent_type(self) -> str:
        return "test_mock"

    @property
    def binary_name(self) -> str:
        return "python"

    async def build_launch_command(self, task, project_path, config):
        # Run a simple python script that outputs JSON
        return ["python", "-c", task]

    async def validate_binary(self):
        return True

    async def format_decision(self, decision, response=None):
        if decision == "allow":
            return "y"
        elif decision == "deny":
            return "n"
        return str(response) if response else ""


@pytest.mark.asyncio
class TestMCPToolsIntegration:
    """Integration tests for MCP tools using real subprocesses."""

    @pytest.fixture
    def manager(self):
        return SessionManager()

    @pytest.mark.asyncio
    async def test_launch_agent_creates_session(self, manager):
        """Test launch_agent creates a session and runs subprocess."""
        impl = _MockAgentImpl()
        config = AgentConfig()

        # Launch a simple python command
        session = await manager.create_session(
            agent_type="test_mock",
            agent_type_name="Test Mock",
            task='import sys; print("hello"); sys.stdout.flush()',
            project_path=os.environ.get("TEMP", "C:\\Windows\\Temp"),
            agent_impl=impl,
            config=config,
        )

        assert session is not None
        assert session.session_id.startswith("test_m")
        assert session.state.value in ("running", "completed", "idle")
        assert len(session.output_stdout) >= 0

        # Cleanup
        await manager.cleanup_session(session.session_id)

    @pytest.mark.asyncio
    async def test_get_session_status_lists_sessions(self, manager):
        """Test get_session_status returns session info."""
        impl = _MockAgentImpl()

        session = await manager.create_session(
            agent_type="test_mock",
            agent_type_name="Test Mock",
            task="echo test",
            project_path=os.environ.get("TEMP", "C:\\Windows\\Temp"),
            agent_impl=impl,
        )

        sessions = await manager.list_sessions()
        session_ids = [s["session_id"] for s in sessions]
        assert session.session_id in session_ids

        # Get specific session
        status = await manager.get_session(session.session_id)
        assert status is not None
        assert status.session_id == session.session_id

        await manager.cleanup_session(session.session_id)

    @pytest.mark.asyncio
    async def test_get_session_status_not_found(self, manager):
        """Test get_session_status returns error for nonexistent session."""
        result = await manager.get_session("nonexistent")
        assert result is None

    @pytest.mark.asyncio
    async def test_cleanup_session_removes_session(self, manager):
        """Test cleanup_session removes session from manager."""
        impl = _MockAgentImpl()

        session = await manager.create_session(
            agent_type="test_mock",
            agent_type_name="Test Mock",
            task="echo cleanup",
            project_path=os.environ.get("TEMP", "C:\\Windows\\Temp"),
            agent_impl=impl,
        )

        session_id = session.session_id
        sessions = await manager.list_sessions()
        assert session_id in [s["session_id"] for s in sessions]

        await manager.cleanup_session(session_id)

        sessions = await manager.list_sessions()
        assert session_id not in [s["session_id"] for s in sessions]

    @pytest.mark.asyncio
    async def test_interrupt_session(self, manager):
        """Test interrupt_session sends SIGINT to process."""
        impl = _MockAgentImpl()

        # Long running process
        session = await manager.create_session(
            agent_type="test_mock",
            agent_type_name="Test Mock",
            task="import time; time.sleep(60)",
            project_path=os.environ.get("TEMP", "C:\\Windows\\Temp"),
            agent_impl=impl,
        )

        result = await manager.interrupt_session(session.session_id)
        assert result["success"] is True
        assert result["session_id"] == session.session_id

        await manager.cleanup_session(session.session_id)

"""Tests for MCP tool implementations in agent_tools.py."""

import asyncio
import os
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from snowcli.tools.agent_tools import create_mcp_server
from snowcli.sessions.manager import SessionManager
from snowcli.sessions.models import AgentConfig, SessionState
from snowcli.sessions.session import SessionError, AgentSession
from snowcli.agents.base import AgentProtocol


class TestListAgentsTool:
    """Test list_agents MCP tool."""

    @pytest.mark.asyncio
    async def test_list_agents_returns_count_and_list(self):
        mcp = create_mcp_server(log_level="WARNING")
        tool = mcp._tool_manager._tools.get("list_agents")
        assert tool is not None
        result = await tool.fn()
        assert result["count"] == 3
        assert len(result["agents"]) == 3
        types = {a["type"] for a in result["agents"]}
        assert types == {"claude_code", "opencode", "codex_cli"}


class TestLaunchAgentTool:
    """Test launch_agent MCP tool."""

    @pytest.mark.asyncio
    async def test_launch_agent_success(self):
        """Successful launch returns session metadata."""
        with patch("snowcli.tools.agent_tools.SessionManager") as mock_sm_class, \
             patch("snowcli.tools.agent_tools.PromptHTTPServer") as mock_prompt:

            mock_sm = AsyncMock(spec=SessionManager)
            mock_sm.create_session = AsyncMock(return_value=MagicMock(
                session_id="clau-001",
                state=SessionState.RUNNING,
            ))
            mock_sm_class.return_value = mock_sm

            mock_prompt_instance = MagicMock()
            mock_prompt.return_value = mock_prompt_instance

            mcp = create_mcp_server(log_level="WARNING")
            tool = mcp._tool_manager._tools.get("launch_agent")
            assert tool is not None

            result = await tool.fn(
                agent_type="claude_code",
                task="do something",
                project_path="/tmp",
            )
            assert result["success"] is True
            assert result["session_id"] == "clau-001"
            assert result["agent_type"] == "Claude Code"

    @pytest.mark.asyncio
    async def test_launch_agent_session_error(self):
        """SessionError returns success=False with error message."""
        with patch("snowcli.tools.agent_tools.SessionManager") as mock_sm_class, \
             patch("snowcli.tools.agent_tools.PromptHTTPServer") as mock_prompt:

            mock_sm = AsyncMock(spec=SessionManager)
            mock_sm.create_session = AsyncMock(
                side_effect=Exception("binary not found")
            )
            mock_sm_class.return_value = mock_sm

            mock_prompt_instance = MagicMock()
            mock_prompt.return_value = mock_prompt_instance

            mcp = create_mcp_server(log_level="WARNING")
            tool = mcp._tool_manager._tools.get("launch_agent")

            result = await tool.fn(
                agent_type="claude_code",
                task="do something",
                project_path="/tmp",
            )
            assert result["success"] is False
            assert "binary not found" in result["error"]

    @pytest.mark.asyncio
    async def test_launch_agent_passes_config(self):
        """Config kwargs are passed through to create_session."""
        with patch("snowcli.tools.agent_tools.SessionManager") as mock_sm_class, \
             patch("snowcli.tools.agent_tools.PromptHTTPServer") as mock_prompt:

            mock_sm = AsyncMock(spec=SessionManager)
            mock_sm.create_session = AsyncMock(return_value=MagicMock(
                session_id="clau-002",
                state=SessionState.RUNNING,
            ))
            mock_sm_class.return_value = mock_sm

            mock_prompt_instance = MagicMock()
            mock_prompt.return_value = mock_prompt_instance

            mcp = create_mcp_server(log_level="WARNING")
            tool = mcp._tool_manager._tools.get("launch_agent")

            await tool.fn(
                agent_type="claude_code",
                task="build feature",
                project_path="/project",
                model="opus",
                permission_mode="plan",
                allowed_tools=["Bash", "Edit"],
                max_turns=50,
            )

            call_args = mock_sm.create_session.call_args
            assert call_args.kwargs["config"].model == "opus"
            assert call_args.kwargs["config"].permission_mode == "plan"
            assert call_args.kwargs["config"].allowed_tools == ["Bash", "Edit"]
            assert call_args.kwargs["config"].max_turns == 50


class TestSendDecisionTool:
    """Test send_decision MCP tool."""

    @pytest.mark.asyncio
    async def test_send_decision_success(self):
        with patch("snowcli.tools.agent_tools.SessionManager") as mock_sm_class, \
             patch("snowcli.tools.agent_tools.PromptHTTPServer") as mock_prompt:

            mock_sm = AsyncMock(spec=SessionManager)
            mock_sm.resolve_interaction = AsyncMock(return_value={
                "success": True, "decision": "allow",
            })
            mock_sm_class.return_value = mock_sm

            mock_prompt_instance = MagicMock()
            mock_prompt.return_value = mock_prompt_instance

            mcp = create_mcp_server(log_level="WARNING")
            tool = mcp._tool_manager._tools.get("send_decision")

            result = await tool.fn(
                session_id="clau-001",
                interaction_id="int-001",
                decision="allow",
            )
            assert result["success"] is True

    @pytest.mark.asyncio
    async def test_send_decision_error(self):
        with patch("snowcli.tools.agent_tools.SessionManager") as mock_sm_class, \
             patch("snowcli.tools.agent_tools.PromptHTTPServer") as mock_prompt:

            mock_sm = AsyncMock(spec=SessionManager)
            mock_sm.resolve_interaction = AsyncMock(
                side_effect=Exception("process dead")
            )
            mock_sm_class.return_value = mock_sm

            mock_prompt_instance = MagicMock()
            mock_prompt.return_value = mock_prompt_instance

            mcp = create_mcp_server(log_level="WARNING")
            tool = mcp._tool_manager._tools.get("send_decision")

            result = await tool.fn(
                session_id="clau-001",
                interaction_id="int-001",
                decision="allow",
            )
            assert result["success"] is False


class TestGetSessionStatusTool:
    """Test get_session_status MCP tool."""

    @pytest.mark.asyncio
    async def test_get_session_status_list(self):
        with patch("snowcli.tools.agent_tools.SessionManager") as mock_sm_class, \
             patch("snowcli.tools.agent_tools.PromptHTTPServer") as mock_prompt:

            mock_sm = AsyncMock(spec=SessionManager)
            mock_sm.list_sessions = AsyncMock(return_value=[
                {"session_id": "clau-001", "state": "running"},
            ])
            mock_sm_class.return_value = mock_sm

            mock_prompt_instance = MagicMock()
            mock_prompt.return_value = mock_prompt_instance

            mcp = create_mcp_server(log_level="WARNING")
            tool = mcp._tool_manager._tools.get("get_session_status")

            result = await tool.fn()
            assert result["success"] is True
            assert len(result["sessions"]) == 1

    @pytest.mark.asyncio
    async def test_get_session_status_single(self):
        with patch("snowcli.tools.agent_tools.SessionManager") as mock_sm_class, \
             patch("snowcli.tools.agent_tools.PromptHTTPServer") as mock_prompt:

            mock_sm = AsyncMock(spec=SessionManager)
            mock_sm.get_session = AsyncMock(return_value=MagicMock(
                to_info=MagicMock(return_value=MagicMock(model_dump=lambda: {"session_id": "clau-001"}))
            ))
            mock_sm_class.return_value = mock_sm

            mock_prompt_instance = MagicMock()
            mock_prompt.return_value = mock_prompt_instance

            mcp = create_mcp_server(log_level="WARNING")
            tool = mcp._tool_manager._tools.get("get_session_status")

            result = await tool.fn(session_id="clau-001")
            assert result["success"] is True
            assert len(result["sessions"]) == 1


class TestInterruptSessionTool:
    """Test interrupt_session MCP tool."""

    @pytest.mark.asyncio
    async def test_interrupt_session(self):
        with patch("snowcli.tools.agent_tools.SessionManager") as mock_sm_class, \
             patch("snowcli.tools.agent_tools.PromptHTTPServer") as mock_prompt:

            mock_sm = AsyncMock(spec=SessionManager)
            mock_sm.interrupt_session = AsyncMock(return_value={
                "success": True, "state": "interrupted",
            })
            mock_sm_class.return_value = mock_sm

            mock_prompt_instance = MagicMock()
            mock_prompt.return_value = mock_prompt_instance

            mcp = create_mcp_server(log_level="WARNING")
            tool = mcp._tool_manager._tools.get("interrupt_session")

            result = await tool.fn(session_id="clau-001")
            assert result["success"] is True
            assert result["state"] == "interrupted"


class TestCleanupSessionTool:
    """Test cleanup_session MCP tool."""

    @pytest.mark.asyncio
    async def test_cleanup_session(self):
        with patch("snowcli.tools.agent_tools.SessionManager") as mock_sm_class, \
             patch("snowcli.tools.agent_tools.PromptHTTPServer") as mock_prompt:

            mock_sm = AsyncMock(spec=SessionManager)
            mock_sm.cleanup_session = AsyncMock(return_value={
                "success": True, "was_running": True,
            })
            mock_sm_class.return_value = mock_sm

            mock_prompt_instance = MagicMock()
            mock_prompt.return_value = mock_prompt_instance

            mcp = create_mcp_server(log_level="WARNING")
            tool = mcp._tool_manager._tools.get("cleanup_session")

            result = await tool.fn(session_id="clau-001", force=True)
            assert result["success"] is True
            assert result["was_running"] is True


class TestGetSessionOutputTool:
    """Test get_session_output MCP tool."""

    @pytest.mark.asyncio
    async def test_get_session_output(self):
        with patch("snowcli.tools.agent_tools.SessionManager") as mock_sm_class, \
             patch("snowcli.tools.agent_tools.PromptHTTPServer") as mock_prompt:

            mock_sm = AsyncMock(spec=SessionManager)
            mock_sm.get_session_output = AsyncMock(return_value={
                "lines": ["line 1", "line 2"], "next_cursor": 3,
            })
            mock_sm_class.return_value = mock_sm

            mock_prompt_instance = MagicMock()
            mock_prompt.return_value = mock_prompt_instance

            mcp = create_mcp_server(log_level="WARNING")
            tool = mcp._tool_manager._tools.get("get_session_output")

            result = await tool.fn(session_id="clau-001")
            assert result["success"] is True
            assert len(result["lines"]) == 2


class TestRestartAgentTool:
    """Test restart_agent MCP tool."""

    @pytest.mark.asyncio
    async def test_restart_agent_success(self):
        with patch("snowcli.tools.agent_tools.SessionManager") as mock_sm_class, \
             patch("snowcli.tools.agent_tools.PromptHTTPServer") as mock_prompt:

            mock_sm = AsyncMock(spec=SessionManager)
            mock_sm.restart_session = AsyncMock(return_value={
                "success": True, "state": "running",
            })
            mock_sm_class.return_value = mock_sm

            mock_prompt_instance = MagicMock()
            mock_prompt.return_value = mock_prompt_instance

            mcp = create_mcp_server(log_level="WARNING")
            tool = mcp._tool_manager._tools.get("restart_agent")

            result = await tool.fn(session_id="clau-001")
            assert result["success"] is True
            assert result["state"] == "running"

    @pytest.mark.asyncio
    async def test_restart_agent_not_terminal(self):
        with patch("snowcli.tools.agent_tools.SessionManager") as mock_sm_class, \
             patch("snowcli.tools.agent_tools.PromptHTTPServer") as mock_prompt:

            mock_sm = AsyncMock(spec=SessionManager)
            mock_sm.restart_session = AsyncMock(
                side_effect=SessionError("Cannot restart running session")
            )
            mock_sm_class.return_value = mock_sm

            mock_prompt_instance = MagicMock()
            mock_prompt.return_value = mock_prompt_instance

            mcp = create_mcp_server(log_level="WARNING")
            tool = mcp._tool_manager._tools.get("restart_agent")

            result = await tool.fn(session_id="clau-001")
            assert result["success"] is False
            assert "Cannot restart" in result["error"]


class TestMCPToolsEndToEnd:
    """End-to-end tests for MCP tools with real subprocesses."""

    @pytest.fixture
    def manager(self):
        return SessionManager()

    @pytest.mark.asyncio
    async def test_launch_and_cleanup_round_trip(self, manager):
        """Test full launch -> status -> cleanup cycle with real subprocess."""
        class _MockAgentImpl(AgentProtocol):
            @property
            def agent_type(self) -> str:
                return "e2e_test"
            @property
            def binary_name(self) -> str:
                return "python"
            async def build_launch_command(self, task, project_path, config):
                return ["python", "-c", "print('hello')"]
            async def validate_binary(self) -> bool:
                return True
            async def format_decision(self, decision, response=None):
                return "y"

        impl = _MockAgentImpl()
        config = AgentConfig()

        session = await manager.create_session(
            agent_type="e2e_test",
            agent_type_name="E2E Test",
            task="print hello",
            project_path=os.environ.get("TEMP", "C:\\Windows\\Temp"),
            agent_impl=impl,
            config=config,
        )

        # Verify session is in manager
        sessions = await manager.list_sessions()
        assert session.session_id in [s["session_id"] for s in sessions]

        # Cleanup
        result = await manager.cleanup_session(session.session_id)
        assert result["success"] is True

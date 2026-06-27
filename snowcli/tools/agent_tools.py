"""MCP tool implementations for SnowCLI."""

from __future__ import annotations

import logging
from typing import Any

from mcp.server.fastmcp import FastMCP

from snowcli.agents.registry import get_agent_class, get_agent_info, list_available_agents
from snowcli.config import get_int
from snowcli.interceptors.prompt_http_server import PromptHTTPServer
from snowcli.sessions.manager import SessionManager, SessionError
from snowcli.sessions.models import AgentConfig

logger = logging.getLogger(__name__)


def create_mcp_server(log_level: str | None = None) -> FastMCP:
    """Create and configure the FastMCP server with all tools registered."""
    mcp = FastMCP(
        name="snowcli",
        instructions="MCP server for orchestrating coding agent CLIs (Claude Code, Codex, OpenCode)",
        log_level=log_level or "INFO",
    )

    session_manager = SessionManager()
    prompt_server = PromptHTTPServer(session_manager, port=get_int("snowcli_http_prompt_port", 8765))
    # Wire prompt server reference so resolve_interaction can unblock HTTP callbacks
    session_manager.set_prompt_server(prompt_server)

    # Register all tools
    _register_tools(mcp, session_manager, prompt_server)

    return mcp


def _register_tools(mcp: FastMCP, sm: SessionManager, prompt_server: PromptHTTPServer) -> None:
    """Register all MCP tools."""

    @mcp.tool()
    async def list_agents() -> dict[str, Any]:
        """List available coding agent types and their requirements."""
        agents = list_available_agents()
        return {
            "agents": agents,
            "count": len(agents),
        }

    @mcp.tool()
    async def launch_agent(
        agent_type: str,
        task: str,
        project_path: str,
        model: str | None = None,
        permission_mode: str | None = None,
        allowed_tools: list[str] | None = None,
        max_turns: int | None = None,
        env_overrides: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        """Launch a coding agent session with the specified configuration.

        Args:
            agent_type: One of 'claude_code', 'opencode', 'codex_cli'
            task: The prompt/task to give the agent
            project_path: Working directory for the agent
            model: Optional model override
            permission_mode: Permission handling mode (e.g. 'plan')
            allowed_tools: List of tool names to auto-approve
            max_turns: Maximum number of agentic turns
            env_overrides: Additional environment variables for the subprocess

        Returns:
            Session metadata including session_id and status
        """
        try:
            agent_cls = get_agent_class(agent_type)
            agent_impl = agent_cls()

            config = AgentConfig(
                model=model,
                permission_mode=permission_mode,
                allowed_tools=allowed_tools,
                max_turns=max_turns,
                env_overrides=env_overrides,
            )

            session = await sm.create_session(
                agent_type=agent_type,
                agent_type_name=get_agent_info(agent_type)["name"],
                task=task,
                project_path=project_path,
                agent_impl=agent_impl,
                config=config,
            )

            return {
                "success": True,
                "session_id": session.session_id,
                "status": session.state,
                "agent_type": get_agent_info(agent_type)["name"],
                "project_path": project_path,
            }

        except SessionError as exc:
            return {"success": False, "error": str(exc)}
        except Exception as exc:
            return {"success": False, "error": f"Launch failed: {exc}"}

    @mcp.tool()
    async def send_decision(
        session_id: str,
        interaction_id: str,
        decision: str,
        response: str | dict | None = None,
    ) -> dict[str, Any]:
        """Send a decision for a pending agent interaction.

        This feeds the parent agent's approval/denial/answer back into the
        agent subprocess, unblocking it to continue execution.

        Args:
            session_id: The session that has the pending interaction
            interaction_id: The specific interaction to resolve
            decision: One of 'allow', 'deny', 'answer'
            response: Optional response data (tool result, text answer, etc.)

        Returns:
            Result of the decision injection
        """
        try:
            result = await sm.resolve_interaction(
                session_id, interaction_id, decision, response
            )
            return result

        except SessionError as exc:
            return {"success": False, "error": str(exc)}
        except Exception as exc:
            return {"success": False, "error": f"send_decision failed: {exc}"}

    @mcp.tool()
    async def get_session_status(session_id: str | None = None) -> dict[str, Any]:
        """Get status of agent sessions.

        If session_id is provided, returns status of that specific session.
        Otherwise returns status of all active sessions.

        Returns:
            List of session info dicts with state, output count, pending interactions
        """
        try:
            if session_id:
                session = await sm.get_session(session_id)
                if session is None:
                    return {"success": False, "error": f"Session not found: {session_id}"}
                return {"success": True, "sessions": [session.to_info().model_dump()]}
            else:
                sessions = await sm.list_sessions()
                return {"success": True, "sessions": sessions}

        except Exception as exc:
            return {"success": False, "error": f"get_session_status failed: {exc}"}

    @mcp.tool()
    async def get_session_output(
        session_id: str,
        from_line: int | None = None,
        tail: int | None = None,
    ) -> dict[str, Any]:
        """Get session stdout/stderr output with cursor-based pagination.

        Args:
            session_id: The session to get output for
            from_line: Start from this 0-indexed line number
            tail: Only return the last N lines

        Returns:
            Output lines with cursor information
        """
        try:
            result = await sm.get_session_output(session_id, from_line, tail)
            return {"success": True, **result}

        except SessionError as exc:
            return {"success": False, "error": str(exc)}
        except Exception as exc:
            return {"success": False, "error": f"get_session_output failed: {exc}"}

    @mcp.tool()
    async def interrupt_session(session_id: str) -> dict[str, Any]:
        """Send interrupt signal (SIGINT/Ctrl+C) to an agent session.

        This pauses the agent mid-task, allowing the parent agent to
        inspect state or make decisions.

        Args:
            session_id: The session to interrupt

        Returns:
            Result of the interrupt operation
        """
        try:
            result = await sm.interrupt_session(session_id)
            return result

        except SessionError as exc:
            return {"success": False, "error": str(exc)}
        except Exception as exc:
            return {"success": False, "error": f"interrupt_session failed: {exc}"}

    @mcp.tool()
    async def cleanup_session(
        session_id: str,
        force: bool = False,
    ) -> dict[str, Any]:
        """Terminate an agent session and clean up resources.

        Args:
            session_id: The session to clean up
            force: If True, kill the process; if False, graceful shutdown

        Returns:
            Result of the cleanup operation
        """
        try:
            result = await sm.cleanup_session(session_id, force)
            return result

        except SessionError as exc:
            return {"success": False, "error": str(exc)}
        except Exception as exc:
            return {"success": False, "error": f"cleanup_session failed: {exc}"}

    @mcp.tool()
    async def restart_agent(session_id: str) -> dict[str, Any]:
        """Restart a terminated or crashed agent session.

        Restarts the subprocess with the same configuration as the original
        session. Only works for sessions in a terminal state
        (completed, terminated, or crashed).

        Args:
            session_id: The session to restart

        Returns:
            Result of the restart operation
        """
        try:
            result = await sm.restart_session(session_id)
            return result

        except SessionError as exc:
            return {"success": False, "error": str(exc)}
        except Exception as exc:
            return {"success": False, "error": f"restart failed: {exc}"}

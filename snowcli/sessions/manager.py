"""SessionManager singleton: create/lookup/cleanup sessions and manage pending interactions."""

import asyncio
import logging
import uuid
from datetime import datetime, timezone
from typing import Any

from snowcli.sessions.models import (
    AgentConfig,
    InteractionDecision,
    InteractionRequest,
    InteractionType,
    PendingInteraction,
    SessionState,
)
from snowcli.sessions.session import AgentSession, SessionError
from snowcli.agents.registry import get_interceptor

logger = logging.getLogger(__name__)


class SessionManager:
    """Async-safe manager for coding agent sessions."""

    def __init__(self) -> None:
        self._sessions: dict[str, AgentSession] = {}
        self._lock = asyncio.Lock()
        # Optional reference to prompt HTTP server for resolving blocked callbacks
        self._prompt_server: Any = None

    def set_prompt_server(self, prompt_server: Any) -> None:
        """Set reference to PromptHTTPServer for resolution of blocked callbacks."""
        self._prompt_server = prompt_server

    async def create_session(
        self,
        agent_type: str,
        agent_type_name: str,
        task: str,
        project_path: str,
        agent_impl,  # AgentProtocol implementation
        config: AgentConfig | None = None,
    ) -> AgentSession:
        """Create and launch a new agent session."""
        async with self._lock:
            session = AgentSession(
                session_id="",  # Will be set shortly
                agent_type_name=agent_type_name,
                task=task,
                project_path=project_path,
                config=config or AgentConfig(),
                agent_impl=agent_impl,
                session_manager=self,  # needed for interaction forwarding
            )
            # Set agent-specific interceptor for output scanning
            session.set_interceptor(get_interceptor(agent_type))
            # Override session_id with a fixed one based on agent_type+task for predictability
            session.session_id = f"{agent_type[:6]}-{uuid.uuid4().hex[:8]}"
            self._sessions[session.session_id] = session

        try:
            await session.launch()
        except Exception:
            async with self._lock:
                self._sessions.pop(session.session_id, None)
            raise

        return session

    async def get_session(self, session_id: str) -> AgentSession | None:
        """Look up a session by ID. Returns None if not found."""
        async with self._lock:
            return self._sessions.get(session_id)

    async def list_sessions(self) -> list[dict]:
        """Return summary info for all sessions."""
        async with self._lock:
            return [s.to_info().model_dump() for s in self._sessions.values()]

    async def record_interaction(
        self,
        session_id: str,
        interaction: InteractionRequest,
    ) -> str:
        """Record a pending interaction for a session. Returns interaction_id."""
        async with self._lock:
            session = self._sessions.get(session_id)
            if not session:
                raise ValueError(f"Session not found: {session_id}")

            pending = PendingInteraction(
                interaction_id=interaction.interaction_id,
                request=interaction,
            )
            session.pending_interactions[interaction.interaction_id] = pending
            session.transition("pending_input")
            session.last_activity = datetime.now(timezone.utc)

            logger.info(
                "Recorded interaction %s for session %s (type=%s)",
                interaction.interaction_id[:8], session_id[:8], interaction.interaction_type.value,
            )
            return interaction.interaction_id

    async def resolve_interaction(
        self,
        session_id: str,
        interaction_id: str,
        decision: str,
        response: str | dict | None = None,
    ) -> dict:
        """Resolve a pending interaction by sending the decision to the process."""
        async with self._lock:
            session = self._sessions.get(session_id)
            if not session:
                raise ValueError(f"Session not found: {session_id}")

            pending = session.pending_interactions.pop(interaction_id, None)
            if not pending:
                raise ValueError(f"Interaction not found: {interaction_id}")

            # Guard against process exiting between pop and send_decision
            if not session.is_alive:
                raise SessionError("Process exited before decision could be sent")

        try:
            formatted = await session.send_decision(decision, response)
            # Clear pending state and go back to running
            session.transition("running")
            result = {
                "success": True,
                "session_id": session_id,
                "interaction_id": interaction_id,
                "decision": decision,
                "formatted_response": formatted,
                "state": session.state.value,
            }

            # Resolve the blocked HTTP callback if a prompt server is registered
            if self._prompt_server:
                resolution_result = {"decision": decision}
                if response is not None:
                    resolution_result["result"] = response
                self._prompt_server.resolve_prompt(interaction_id, resolution_result)

            return result

        except Exception as exc:
            # Re-insert the interaction if injection failed
            session.pending_interactions[interaction_id] = pending
            raise SessionError(f"Failed to send decision: {exc}") from exc

    async def interrupt_session(self, session_id: str) -> dict:
        """Send interrupt signal to a session."""
        async with self._lock:
            session = self._sessions.get(session_id)
            if not session:
                raise ValueError(f"Session not found: {session_id}")

        await session.interrupt()
        return {"success": True, "session_id": session_id, "state": session.state.value}

    async def cleanup_session(self, session_id: str, force: bool = False) -> dict:
        """Terminate a session and remove it from the manager."""
        async with self._lock:
            session = self._sessions.pop(session_id, None)

        if session is None:
            raise ValueError(f"Session not found: {session_id}")

        await session.cleanup(force=force)
        return {
            "success": True,
            "session_id": session_id,
            "was_running": session.state.value not in ("idle", "terminated", "crashed"),
        }

    async def restart_session(self, session_id: str) -> dict:
        """Restart a terminated/crashed session with the same configuration."""
        async with self._lock:
            session = self._sessions.get(session_id)
            if not session:
                raise ValueError(f"Session not found: {session_id}")
            if not session.is_terminal:
                raise SessionError(
                    f"Cannot restart session in state {session.state.value}"
                )

        await session.restart()
        return {
            "success": True,
            "session_id": session_id,
            "state": session.state.value,
        }

    async def get_session_output(
        self, session_id: str, from_line: int | None = None, tail: int | None = None
    ) -> dict:
        """Retrieve output lines for a session with cursor-based pagination."""
        async with self._lock:
            session = self._sessions.get(session_id)
            if not session:
                raise ValueError(f"Session not found: {session_id}")

            all_lines = session.output_stdout + session.output_stderr
            if from_line is not None:
                all_lines = all_lines[from_line:]
            if tail is not None:
                all_lines = all_lines[-tail:]

            return {
                "session_id": session_id,
                "lines": all_lines,
                "next_cursor": session.last_output_line_count + len(all_lines),
                "total_lines": session.last_output_line_count,
            }

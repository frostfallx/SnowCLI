"""Tests for MCP tools (unit tests without real subprocesses)."""

import pytest
from snowcli.sessions.manager import SessionManager


class TestSessionManager:
    @pytest.fixture
    def manager(self):
        return SessionManager()

    @pytest.mark.asyncio
    async def test_list_empty_sessions(self, manager):
        sessions = await manager.list_sessions()
        assert sessions == []

    @pytest.mark.asyncio
    async def test_get_nonexistent_session(self, manager):
        session = await manager.get_session("nonexistent")
        assert session is None

    @pytest.mark.asyncio
    async def test_record_interaction_nonexistent_session(self, manager):
        from snowcli.sessions.models import InteractionRequest, InteractionType
        from datetime import datetime

        interaction = InteractionRequest(
            interaction_type=InteractionType.TOOL_APPROVAL,
            agent_type="claude_code",
            session_id="fake",
            question_text="test",
        )
        with pytest.raises(ValueError, match="Session not found"):
            await manager.record_interaction("fake", interaction)

    @pytest.mark.asyncio
    async def test_cleanup_nonexistent_session(self, manager):
        with pytest.raises(ValueError, match="Session not found"):
            await manager.cleanup_session("nonexistent")

    @pytest.mark.asyncio
    async def test_get_session_output_nonexistent(self, manager):
        with pytest.raises(ValueError, match="Session not found"):
            await manager.get_session_output("nonexistent")

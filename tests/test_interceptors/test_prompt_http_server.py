"""Tests for prompt_http_server — HTTP endpoint for Claude Code permission callbacks."""

import asyncio

import pytest
from aiohttp.test_utils import TestClient, TestServer

from snowcli.sessions.manager import SessionManager
from snowcli.interceptors.prompt_http_server import PromptHTTPServer


class TestPromptResolution:
    """Test resolve_prompt and resolution dict management."""

    @pytest.mark.asyncio
    async def test_resolve_prompt_finds_and_resolves(self):
        """resolve_prompt sets the future result correctly."""
        sm = SessionManager()
        server = PromptHTTPServer(sm, port=8800)

        loop = asyncio.get_event_loop()
        future: asyncio.Future = loop.create_future()
        Resolution = type(
            "Resolution",
            (),
            {
                "interaction_id": "res-001",
                "session_id": "test-001",
                "future": future,
                "resolved": False,
                "tool_name": "Bash",
            },
        )
        server._resolutions["res-001"] = Resolution()

        server.resolve_prompt("res-001", {"decision": "allow"})

        assert future.done()
        assert future.result() == {"decision": "allow"}

        res = server._resolutions["res-001"]
        assert res.resolved is True

    @pytest.mark.asyncio
    async def test_resolve_prompt_missing_id(self):
        """resolve_prompt for unknown interaction_id is a no-op."""
        server = PromptHTTPServer(SessionManager(), port=8801)
        server.resolve_prompt("nonexistent", {"decision": "allow"})

    @pytest.mark.asyncio
    async def test_resolve_prompt_already_done(self):
        """Already-resolved future is ignored."""
        server = PromptHTTPServer(SessionManager(), port=8802)

        loop = asyncio.get_event_loop()
        future: asyncio.Future = loop.create_future()
        future.set_result("already done")
        Resolution = type(
            "Resolution",
            (),
            {
                "interaction_id": "res-002",
                "session_id": "test-001",
                "future": future,
                "resolved": False,
                "tool_name": "Bash",
            },
        )
        server._resolutions["res-002"] = Resolution()

        server.resolve_prompt("res-002", {"decision": "allow"})
        assert future.result() == "already done"

    @pytest.mark.asyncio
    async def test_get_resolutions_returns_copy(self):
        server = PromptHTTPServer(SessionManager(), port=8803)
        server._resolutions["r1"] = "res1"
        server._resolutions["r2"] = "res2"
        result = server.get_resolutions()
        assert result == {"r1": "res1", "r2": "res2"}
        result["r3"] = "res3"
        assert len(server._resolutions) == 2


class TestPromptHTTPServerLifecycle:
    """Test the HTTP server start/stop and endpoint behavior."""

    @pytest.mark.asyncio
    async def test_start_stop_lifecycle(self):
        server = PromptHTTPServer(SessionManager(), port=8804)
        await server.start()
        assert server._site is not None
        await server.stop()

    @pytest.mark.asyncio
    async def test_handle_prompt_invalid_json(self):
        """POST non-JSON returns 400 with an error message."""
        server = PromptHTTPServer(SessionManager(), port=8805)
        await server.start()
        try:
            async with TestClient(TestServer(server._app)) as client:
                resp = await client.post(
                    "/prompt",
                    data="not json",
                    headers={"Content-Type": "application/json"},
                )
                assert resp.status == 400
                body = await resp.text()
                assert "error" in body.lower() or "invalid" in body.lower()
        finally:
            await server.stop()

    @pytest.mark.asyncio
    async def test_handle_prompt_success(self):
        """Valid POST with existing session and resolution succeeds."""
        sm = SessionManager()
        server = PromptHTTPServer(sm, port=8806)
        await server.start()
        try:
            async with TestClient(TestServer(server._app)) as client:
                # Manually register a session so record_interaction works
                from unittest.mock import MagicMock
                mock_session = MagicMock()
                mock_session.session_id = "test-001"
                mock_session.state.value = "running"
                mock_session.pending_interactions = {}
                mock_session.output_stdout = []
                mock_session.output_stderr = []
                mock_session.last_output_line_count = 0
                mock_session.transition = MagicMock()
                sm._sessions["test-001"] = mock_session

                data = {
                    "session_id": "test-001",
                    "tool_name": "Bash",
                    "input": {"command": "ls"},
                    "prompt": "Allow Bash?",
                }

                async def resolve_after_delay():
                    await asyncio.sleep(0.1)
                    for res in server.get_resolutions().values():
                        if not res.future.done():
                            res.future.set_result({"decision": "allow"})
                            break

                resolver_task = asyncio.create_task(resolve_after_delay())
                resp = await client.post("/prompt", json=data)
                assert resp.status == 200
                body = await resp.json()
                assert body["status"] == "resolved"

                resolver_task.cancel()
                try:
                    await resolver_task
                except asyncio.CancelledError:
                    pass
        finally:
            await server.stop()

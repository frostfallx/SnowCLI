"""Tests for Codex CLI interceptor output parsing."""

import pytest

from snowcli.interceptors.codex_interceptor import CodexInterceptor
from snowcli.sessions.models import InteractionType


@pytest.fixture
def interceptor():
    return CodexInterceptor()


class TestCodexInterceptorParse:
    """Test parse_output method."""

    @pytest.mark.asyncio
    async def test_parse_empty(self, interceptor):
        result = await interceptor.parse_output("")
        assert result == []

    @pytest.mark.asyncio
    async def test_parse_blank_lines_only(self, interceptor):
        result = await interceptor.parse_output("\n\n  \n")
        assert result == []

    @pytest.mark.asyncio
    async def test_parse_no_interaction(self, interceptor):
        result = await interceptor.parse_output("working on the task\nall done")
        assert result == []

    @pytest.mark.asyncio
    async def test_parse_permission_pattern(self, interceptor):
        result = await interceptor.parse_output("permission needed for Bash")
        assert len(result) == 1
        assert result[0].interaction_type == InteractionType.TOOL_APPROVAL

    @pytest.mark.asyncio
    async def test_parse_execute_pattern(self, interceptor):
        """Codex-specific: 'execute' pattern is recognized."""
        result = await interceptor.parse_output("execute: pip install requests")
        assert len(result) == 1
        assert result[0].interaction_type == InteractionType.TOOL_APPROVAL
        assert "execute" in result[0].question_text.lower()

    @pytest.mark.asyncio
    async def test_parse_approve_pattern(self, interceptor):
        result = await interceptor.parse_output("approve this operation?")
        assert len(result) == 1

    @pytest.mark.asyncio
    async def test_parse_confirm_pattern(self, interceptor):
        result = await interceptor.parse_output("confirm to proceed")
        assert len(result) == 1

    @pytest.mark.asyncio
    async def test_parse_tool_request_pattern(self, interceptor):
        result = await interceptor.parse_output("agent wants to: tool request")
        assert len(result) == 1

    @pytest.mark.asyncio
    async def test_parse_run_command_pattern(self, interceptor):
        result = await interceptor.parse_output("run command: ls -la")
        assert len(result) == 1

    @pytest.mark.asyncio
    async def test_parse_multiple_lines(self, interceptor):
        output = "permission needed\nexecute: pip install\nnormal output\nrun command: foo"
        result = await interceptor.parse_output(output)
        assert len(result) == 3

    @pytest.mark.asyncio
    async def test_parse_proceed_pattern(self, interceptor):
        result = await interceptor.parse_output("proceed with the task?")
        assert len(result) == 1

    @pytest.mark.asyncio
    async def test_parse_continue_pattern(self, interceptor):
        result = await interceptor.parse_output("continue? [y/N]")
        assert len(result) == 1

    @pytest.mark.asyncio
    async def test_agent_type_property(self, interceptor):
        assert interceptor.agent_type == "codex_cli"


class TestCodexHTTPCallback:
    """Test process_http_callback method."""

    @pytest.mark.asyncio
    async def test_process_http_callback(self, interceptor):
        data = {
            "tool_name": "Bash",
            "input": {"command": "ls -la"},
            "prompt": "Allow Bash to run: ls -la?",
        }
        req = await interceptor.process_http_callback(data)
        assert req.tool_name == "Bash"
        assert req.question_text == "Allow Bash to run: ls -la?"
        assert req.interaction_type == InteractionType.TOOL_APPROVAL
        assert req.metadata["source"] == "http_callback"

    @pytest.mark.asyncio
    async def test_http_callback_fallback_keys(self, interceptor):
        data = {"tool": "Write", "question": "Edit file?", "tool_input": {"path": "/foo"}}
        req = await interceptor.process_http_callback(data)
        assert req.tool_name == "Write"
        assert req.question_text == "Edit file?"
        assert req.tool_input == {"path": "/foo"}

    @pytest.mark.asyncio
    async def test_http_callback_non_dict_input(self, interceptor):
        data = {"tool_name": "Bash", "input": "raw string"}
        req = await interceptor.process_http_callback(data)
        assert req.tool_input == {"raw": "raw string"}

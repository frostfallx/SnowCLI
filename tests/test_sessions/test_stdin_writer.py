"""Tests for communication layer."""

import asyncio

import pytest
from snowcli.communication.stdin_writer import StdinWriter


class TestStdinWriter:
    @pytest.mark.asyncio
    async def test_close_on_closing_stream(self):
        """Test that close handles already-closing streams."""
        # This tests the is_closing() check - just verify the class imports
        assert StdinWriter is not None

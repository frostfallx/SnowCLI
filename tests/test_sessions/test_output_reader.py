"""Tests for output_reader — async stdout/stderr reading into buffers."""

import asyncio
from unittest.mock import AsyncMock, MagicMock

import pytest

from snowcli.communication.output_reader import (
    OutputBuffer,
    _read_stream,
    start_output_readers,
    stop_output_readers,
)


class TestOutputBuffer:
    """Test OutputBuffer helper."""

    def test_empty_buffers(self):
        buf = OutputBuffer()
        assert buf.stdout == []
        assert buf.stderr == []
        assert buf.total_lines == 0

    def test_total_lines_after_adds(self):
        buf = OutputBuffer()
        buf.stdout.append("out")
        buf.stderr.append("err")
        assert buf.total_lines == 2

    def test_snapshot_all(self):
        buf = OutputBuffer()
        buf.stdout = ["a", "b"]
        buf.stderr = ["c"]
        snapshot = buf.snapshot()
        assert snapshot == ["a", "b", "c"]

    def test_snapshot_from_line(self):
        buf = OutputBuffer()
        buf.stdout = ["a", "b", "c"]
        buf.stderr = ["d"]
        snapshot = buf.snapshot(from_line=2)
        assert snapshot == ["c", "d"]

    def test_snapshot_tail(self):
        buf = OutputBuffer()
        buf.stdout = ["a", "b", "c"]
        buf.stderr = ["d", "e"]
        snapshot = buf.snapshot(tail=2)
        assert snapshot == ["d", "e"]

    def test_snapshot_from_line_and_tail(self):
        buf = OutputBuffer()
        buf.stdout = ["a", "b", "c"]
        buf.stderr = ["d"]
        # from 2 -> ["c", "d"], then tail 1 -> ["d"]
        snapshot = buf.snapshot(from_line=2, tail=1)
        assert snapshot == ["d"]

    def test_cursor_equals_total_lines(self):
        buf = OutputBuffer()
        buf.stdout = ["a"]
        buf.stderr = ["b", "c"]
        assert buf.cursor == 3


class TestReadStream:
    """Test _read_stream async generator."""

    @pytest.mark.asyncio
    async def test_read_stream_empty(self):
        """Reader returns empty bytes immediately — nothing appended."""
        reader = MagicMock(spec=asyncio.StreamReader)
        # Returning empty bytes signals EOF
        reader.readline = AsyncMock(return_value=b"")
        buffer: list[str] = []
        await _read_stream(reader, buffer)
        assert buffer == []

    @pytest.mark.asyncio
    async def test_read_stream_single_line(self):
        """One line of text is decoded and appended."""
        reader = MagicMock(spec=asyncio.StreamReader)
        reader.readline = AsyncMock(side_effect=[b"hello\n", b""])
        buffer: list[str] = []
        await _read_stream(reader, buffer)
        assert buffer == ["hello"]

    @pytest.mark.asyncio
    async def test_read_stream_multiple_lines(self):
        """Multiple lines are each decoded and appended."""
        reader = MagicMock(spec=asyncio.StreamReader)
        reader.readline = AsyncMock(side_effect=[b"a\n", b"b\n", b"c\n", b""])
        buffer: list[str] = []
        await _read_stream(reader, buffer)
        assert buffer == ["a", "b", "c"]

    @pytest.mark.asyncio
    async def test_read_stream_unicode_replacement(self):
        """Bytes that can't decode are replaced, not crashed."""
        reader = MagicMock(spec=asyncio.StreamReader)
        reader.readline = AsyncMock(side_effect=[b"\xff\xfe\n", b""])
        buffer: list[str] = []
        await _read_stream(reader, buffer)
        assert len(buffer) == 1

    @pytest.mark.asyncio
    async def test_read_stream_connection_reset(self):
        """ConnectionResetError breaks out of the loop cleanly."""
        reader = MagicMock(spec=asyncio.StreamReader)
        reader.readline = AsyncMock(side_effect=ConnectionResetError("reset"))
        buffer: list[str] = []
        await _read_stream(reader, buffer)
        assert buffer == []

    @pytest.mark.asyncio
    async def test_read_stream_strips_newlines(self):
        """rstrip removes \n and \r but keeps content."""
        reader = MagicMock(spec=asyncio.StreamReader)
        reader.readline = AsyncMock(side_effect=[b"line\r\n", b"line2\n", b""])
        buffer: list[str] = []
        await _read_stream(reader, buffer)
        assert buffer == ["line", "line2"]


class TestStartStopOutputReaders:
    """Test start_output_readers and stop_output_readers."""

    @pytest.mark.asyncio
    async def test_start_returns_two_tasks(self):
        """start_output_readers returns exactly 2 tasks (stdout + stderr)."""
        process = MagicMock()
        process.stdout = asyncio.StreamReader()
        process.stderr = asyncio.StreamReader()
        stdout_buf: list[str] = []
        stderr_buf: list[str] = []

        tasks = await start_output_readers(process, stdout_buf, stderr_buf)

        assert len(tasks) == 2
        assert all(isinstance(t, asyncio.Task) for t in tasks)

    @pytest.mark.asyncio
    async def test_stop_cancels_tasks(self):
        """stop_output_readers cancels all tasks gracefully."""
        process = MagicMock()
        process.stdout = asyncio.StreamReader()
        process.stderr = asyncio.StreamReader()
        stdout_buf: list[str] = []
        stderr_buf: list[str] = []

        tasks = await start_output_readers(process, stdout_buf, stderr_buf)

        # Wait briefly for tasks to start, then stop
        await asyncio.sleep(0.05)
        await stop_output_readers(tasks)

        for task in tasks:
            assert task.cancelled() or task.done()

    @pytest.mark.asyncio
    async def test_stop_empty_task_list(self):
        """Stopping an empty list is a no-op."""
        await stop_output_readers([])

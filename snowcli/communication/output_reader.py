"""Concurrent asyncio stdout/stderr readers into per-session buffers."""

import asyncio
import logging
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)


@dataclass
class OutputBuffer:
    """Thread-safe (asyncio-safe) ring buffer of output lines."""

    stdout: list[str] = field(default_factory=list)
    stderr: list[str] = field(default_factory=list)
    _lock: asyncio.Lock = field(default_factory=asyncio.Lock, repr=False)

    @property
    def total_lines(self) -> int:
        return len(self.stdout) + len(self.stderr)

    def snapshot(self, from_line: int | None = None, tail: int | None = None) -> list[str]:
        """Return a snapshot of output lines since *from_line* (0-indexed) or last *tail* lines."""
        all_lines = self.stdout + self.stderr
        if from_line is not None:
            all_lines = all_lines[from_line:]
        if tail is not None:
            all_lines = all_lines[-tail:]
        return list(all_lines)

    @property
    def cursor(self) -> int:
        return self.total_lines


async def _read_stream(reader: asyncio.StreamReader, buffer: list[str]) -> None:
    """Read lines from *reader* until EOF, appending each line to *buffer*."""
    while True:
        try:
            line = await reader.readline()
            if not line:
                break
            text = line.decode("utf-8", errors="replace").rstrip("\n\r")
            buffer.append(text)
        except (ConnectionResetError, ValueError, UnicodeDecodeError):
            break
        except asyncio.CancelledError:
            break


async def start_output_readers(
    process: asyncio.subprocess.Process,
    stdout_buf: list[str],
    stderr_buf: list[str],
) -> list[asyncio.Task]:
    """Spawn background tasks to read stdout/stderr of *process* into the given buffers.

    Returns a list of background Tasks that should be kept alive for the
    lifetime of the session.  Call ``stop_output_readers`` to cancel them.
    """
    tasks: list[asyncio.Task] = []
    tasks.append(asyncio.create_task(_read_stream(process.stdout, stdout_buf)))
    tasks.append(asyncio.create_task(_read_stream(process.stderr, stderr_buf)))
    return tasks


async def stop_output_readers(tasks: list[asyncio.Task]) -> None:
    """Cancel background output reader tasks and await their completion."""
    for task in tasks:
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)

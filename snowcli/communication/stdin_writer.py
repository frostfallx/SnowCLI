"""Safe async writes to agent process stdin."""

import asyncio
import logging
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)


@dataclass
class StdinWriter:
    """Async writer for an agent subprocess's stdin."""

    stdin: asyncio.StreamWriter
    _lock: asyncio.Lock = field(default_factory=asyncio.Lock, repr=False)

    async def write(self, data: str) -> None:
        """Write *data* to the process stdin, serializing concurrent writes."""
        if self.stdin.is_closing():
            logger.warning("stdin is closed, dropping write: %r", data)
            return
        async with self._lock:
            try:
                self.stdin.write(data.encode("utf-8"))
                await self.stdin.drain()
            except (ConnectionResetError, BrokenPipeError, asyncio.CancelledError) as exc:
                logger.debug("stdin write failed: %s", exc)

    async def close(self) -> None:
        """Close the stdin stream gracefully."""
        if not self.stdin.is_closing():
            self.stdin.close()
            try:
                await self.stdin.wait_closed()
            except Exception:
                pass

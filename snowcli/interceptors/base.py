"""Abstract base class for prompt interceptors."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from snowcli.sessions.models import InteractionRequest


class InteractionInterceptor(ABC):
    """Intercepts raw output from an agent process and extracts interaction requests."""

    @property
    @abstractmethod
    def agent_type(self) -> str:
        ...

    @abstractmethod
    async def parse_output(self, output: str) -> list[InteractionRequest]:
        """Parse raw output text and return any extracted interaction requests."""
        ...

    @abstractmethod
    async def process_http_callback(self, callback_data: dict[str, Any]) -> InteractionRequest:
        """Process an HTTP callback from an agent's --permission-prompt-tool (e.g. Claude Code).

        Returns the normalized InteractionRequest.
        """
        ...

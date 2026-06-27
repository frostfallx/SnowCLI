"""Abstract base class for coding agent protocol implementations."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from snowcli.sessions.models import AgentConfig


class AgentProtocol(ABC):
    """Interface that every coding agent CLI implementation must satisfy."""

    @property
    @abstractmethod
    def agent_type(self) -> str:
        """Internal type identifier, e.g. 'claude_code'."""
        ...

    @property
    @abstractmethod
    def binary_name(self) -> str:
        """Executable name on PATH, e.g. 'claude'."""
        ...

    @abstractmethod
    async def build_launch_command(
        self,
        task: str,
        project_path: str,
        config: AgentConfig,
    ) -> list[str]:
        """Build the CLI command list to launch the agent with *task* in *project_path*."""
        ...

    @abstractmethod
    async def validate_binary(self) -> bool:
        """Check if the agent CLI binary is installed and accessible on PATH."""
        ...

    @abstractmethod
    async def format_decision(
        self,
        decision: str,
        response: str | dict | None = None,
    ) -> str:
        """Format a decision (allow/deny/answer) as text to write to the agent's stdin.

        Args:
            decision: One of 'allow', 'deny', 'answer'
            response: Optional response data (tool result, text answer, etc.)

        Returns:
            A string to write into the agent process stdin.
        """
        ...

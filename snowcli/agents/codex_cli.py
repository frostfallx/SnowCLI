"""Codex CLI agent implementation.

Codex CLI is Anthropic's coding agent that can run in headless mode.
"""

from __future__ import annotations

import asyncio
import shutil
from typing import Any

from snowcli.agents.base import AgentProtocol
from snowcli.sessions.models import AgentConfig


class CodexCLI(AgentProtocol):
    """Orchestrator for the Codex CLI (OpenAI's codex)."""

    @property
    def agent_type(self) -> str:
        return "codex_cli"

    @property
    def binary_name(self) -> str:
        return "codex"

    # ── Command building ───────────────────────────────────────────

    async def build_launch_command(
        self,
        task: str,
        project_path: str,
        config: AgentConfig,
    ) -> list[str]:
        cmd: list[str] = [
            self.binary_name,
            "--yes",               # auto-approve known operations
        ]

        if config.model:
            cmd.extend(["--model", config.model])

        if config.max_turns is not None:
            cmd.extend(["--max-turns", str(config.max_turns)])

        cmd.append(task)
        return cmd

    # ── Binary validation ──────────────────────────────────────────

    async def validate_binary(self) -> bool:
        loop = asyncio.get_event_loop()
        try:
            result = await loop.run_in_executor(
                None,
                lambda: shutil.which(self.binary_name) is not None,
            )
            return bool(result)
        except Exception:
            return False

    # ── Decision formatting ────────────────────────────────────────

    async def format_decision(
        self,
        decision: str,
        response: str | dict | None = None,
    ) -> str:
        if decision == "allow":
            return "y"
        elif decision == "deny":
            return "n"
        elif decision == "answer":
            if isinstance(response, dict):
                return response.get("answer", str(response))
            return str(response) if response else ""
        return ""

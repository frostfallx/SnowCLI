"""Claude Code agent implementation.

Supports:
- --permission-prompt-tool HTTP callback for permission approvals
- --output-format stream-json for structured output
- --bare mode for clean output without plugins
"""

from __future__ import annotations

import asyncio
import os
import shutil
import subprocess
from typing import Any

from snowcli.agents.base import AgentProtocol
from snowcli.sessions.models import AgentConfig


class ClaudeCodeAgent(AgentProtocol):
    """Orchestrator for the Claude Code CLI (anthropic-claude-code)."""

    @property
    def agent_type(self) -> str:
        return "claude_code"

    @property
    def binary_name(self) -> str:
        return "claude"

    # ── Command building ───────────────────────────────────────────

    async def build_launch_command(
        self,
        task: str,
        project_path: str,
        config: AgentConfig,
    ) -> list[str]:
        cmd: list[str] = [
            self.binary_name,
            "-p",                        # print mode (non-interactive TUI)
            "--verbose",                 # required for --output-format=stream-json
            "--output-format", "stream-json",
            "--bare",
        ]

        if config.model:
            cmd.extend(["--model", config.model])

        if config.permission_mode:
            cmd.extend(["--permission-mode", config.permission_mode])

        if config.allowed_tools:
            cmd.extend(["--allowedTools", ",".join(config.allowed_tools)])

        if config.max_turns is not None:
            cmd.extend(["--max-turns", str(config.max_turns)])

        # Add permission prompt tool HTTP callback if configured
        if config.http_prompt_port is not None:
            port = config.http_prompt_port
        else:
            port = int(os.environ.get("SNOWCLI_HTTP_PROMPT_PORT", "8765"))
        prompt_tool_url = f"http://127.0.0.1:{port}/prompt"
        cmd.extend(["--permission-prompt-tool", prompt_tool_url])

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
        """Format a decision for Claude Code stdin.

        Claude Code in -p (print) mode accepts simple text input:
        - 'y' or 'yes' for allow
        - 'n' or 'no' for deny
        - Free text for answers
        """
        if decision == "allow":
            return "y"
        elif decision == "deny":
            return "n"
        elif decision == "answer":
            if isinstance(response, dict):
                return response.get("answer", str(response))
            return str(response) if response else ""
        return ""

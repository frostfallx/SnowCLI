"""Pydantic models for session state, interaction events, and agent configuration."""

import uuid
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field


# ── Enums ───────────────────────────────────────────────────────────

class SessionState(str, Enum):
    IDLE = "idle"
    LAUNCHING = "launching"
    RUNNING = "running"
    PENDING_INPUT = "pending_input"
    INTERRUPTED = "interrupted"
    COMPLETED = "completed"
    TERMINATED = "terminated"
    CRASHED = "crashed"


class InteractionType(str, Enum):
    TOOL_APPROVAL = "tool_approval"       # Agent wants to use Bash, Edit, Write, etc.
    ASK_USER_QUESTION = "ask_user_question"  # Clarifying question with options
    GENERIC_PROMPT = "generic_prompt"     # Catch-all for unrecognized prompts


class InteractionDecision(str, Enum):
    ALLOW = "allow"
    DENY = "deny"
    ANSWER = "answer"


# ── Interaction request ────────────────────────────────────────────

class InteractionRequest(BaseModel):
    """Normalized interaction request from any coding agent."""

    interaction_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    interaction_type: InteractionType
    agent_type: str = ""                    # Set by normalizer or interceptor
    session_id: str = ""                    # Set by normalizer or interceptor
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    tool_name: str | None = None            # e.g. "Bash", "Write", "AskUserQuestion"
    tool_input: dict[str, Any] | None = None  # The tool's input parameters
    question_text: str | None = None        # Human-readable prompt
    options: list[dict[str, Any]] | None = None  # If AskUserQuestion: label/description choices
    metadata: dict[str, Any] = Field(default_factory=dict)  # Agent-specific extra data


# ── Agent configuration ────────────────────────────────────────────

class AgentConfig(BaseModel):
    """Configuration passed to an agent session at launch time."""

    model: str | None = None
    permission_mode: str | None = None
    allowed_tools: list[str] | None = None
    max_turns: int | None = None
    env_overrides: dict[str, str] | None = None
    session_name: str | None = Field(
        default=None,
        description="Optional name for the session (for easier identification)",
    )
    auto_restart: bool = Field(
        default=False,
        description="Automatically restart crashed sessions (experimental)",
    )
    auto_restart_max_attempts: int = Field(
        default=3,
        description="Maximum restart attempts for crashed sessions",
    )
    auto_restart_delay_sec: float = Field(
        default=1.0,
        description="Delay between restart attempts",
    )
    http_prompt_port: int | None = Field(
        default=None,
        description="Port for HTTP prompt callback server. If None, uses SNOWCLI_HTTP_PROMPT_PORT env var (default 8765).",
    )


# ── Session state ──────────────────────────────────────────────────

class PendingInteraction(BaseModel):
    """A pending interaction waiting for parent agent decision."""

    interaction_id: str
    request: InteractionRequest
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class SessionInfo(BaseModel):
    """Summary of an agent session (used in list/status responses)."""

    session_id: str
    agent_type: str
    state: SessionState
    task: str
    project_path: str
    process_pid: int | None = None
    output_line_count: int = 0
    pending_interactions: list[dict[str, Any]] = Field(default_factory=list)
    session_name: str | None = Field(default=None, description="Optional session name from config")
    started_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    last_activity: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    error_message: str | None = None


# ── State container (composed by session.py:AgentSession) ─────────

class AgentSession(BaseModel):
    """Pure state container for an agent session.

    This is NOT the runtime AgentSession class — it's a Pydantic model
    used as a state bag. The real AgentSession in session.py composes
    this via ``self._state``.
    """

    session_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    agent_type: str = ""
    agent_type_name: str = ""
    task: str = ""
    project_path: str = ""
    config: AgentConfig = Field(default_factory=AgentConfig)
    state: SessionState = SessionState.IDLE

    # Subprocess
    process: Any = None
    process_pid: int | None = None
    output_stdout: list[str] = Field(default_factory=list)
    output_stderr: list[str] = Field(default_factory=list)

    # Interaction tracking
    pending_interactions: dict[str, Any] = Field(default_factory=dict)

    # Lifecycle
    started_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    last_activity: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    background_tasks: list[Any] = Field(default_factory=list, exclude=True)
    error_message: str | None = None

    # Windows subprocess handle (for kill on Windows)
    _proc_handle: Any = None

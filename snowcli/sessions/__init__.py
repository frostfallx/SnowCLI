"""Session management modules.

Re-exports common models for convenience. For SessionManager or AgentSession,
import from the specific submodule to avoid circular dependencies:

    from snowcli.sessions.manager import SessionManager
    from snowcli.sessions.session import AgentSession
"""

from snowcli.sessions.models import (
    AgentConfig,
    InteractionDecision,
    InteractionRequest,
    InteractionType,
    PendingInteraction,
    SessionInfo,
    SessionState,
)

__all__ = [
    "AgentConfig",
    "InteractionDecision",
    "InteractionRequest",
    "InteractionType",
    "PendingInteraction",
    "SessionInfo",
    "SessionState",
]

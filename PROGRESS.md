# SnowCLI Progress Tracker

## Project Summary

MCP server that orchestrates coding agent CLIs (Claude Code, Codex, OpenCode) via subprocess. Parent agent connects via stdio MCP to control coding agents transparently.

## Architecture

```
Parent Agent → MCP Server (FastMCP, stdio) → subprocess spawn → agent CLI
                                               ↓
                                        Prompt HTTP Server (callback)
                                               ↓   (blocking future + resolve)
                                        send_decision → stdin injection

Background: _scan_for_interactions() polls stdout every 2s for interaction events
```

## Test Status

- **178 tests, all passing**
- Added `TestClaudeCodeInterceptor` extensions (4 new tests)
- Added `TestAutoRestart` (4 tests)
- Added `TestMCPToolsEndToEnd` (1 end-to-end test)

## Completed Fixes

### Fix 1: Dual AgentSession Classes ✅
`session.py:AgentSession` composes `models.py:AgentSession` as `self._state`. All state fields delegated via `@property`.

### Fix 2: Cursor Tracking ✅
`last_output_line_count` is a computed property: `len(output_stdout) + len(output_stderr)`.

### Fix 3: Circular Import ✅
`sessions/__init__.py` only exports Pydantic models (no eager import of SessionManager/AgentSession).

### Fix 4: communication/__init__.py ✅
Replaced duplicate StdinWriter code with proper package init.

### Fix 5: SessionState Enum Consistency ✅
`state` setter normalizes strings → `SessionState`. All comparisons use enum.

### Fix 6: Interaction Wrapping ✅
`record_interaction` wraps `InteractionRequest` in `PendingInteraction`.

### Fix 7: HTTP Callback Resolution ✅
`prompt_http_server.py`: `_handle_prompt` creates an `asyncio.Future`, stores it in `self._resolutions`, and `await`s it. `manager.py:resolve_interaction` resolves the future via `prompt_server.resolve_prompt()`. Claude Code's HTTP POST is blocked until `send_decision` arrives.

### Fix 8: Interaction Forwarding Loop ✅
`session.py:AgentSession._scan_for_interactions()` runs as a background task, polling output every 2 seconds, parsing via agent-specific interceptor, and recording interactions with `session_manager.record_interaction()`.

### Fix 9: Agent Interceptors ✅
- `OpenCodeInterceptor` — pattern-based output parser for OpenCode
- `CodexInterceptor` — pattern-based output parser for Codex CLI
- `get_interceptor(agent_type)` in `agents/registry.py`
- All interceptors wired via `manager.create_session()` → `session.set_interceptor()`

### Fix 10: Session Lifecycle Tests ✅
`tests/test_sessions/test_session.py` — 49 tests covering:
- Construction (13 tests) — properties, buffers, timestamps, interceptor
- State machine (10 tests) — transitions, normalization, error, happy path
- Lifecycle properties (8 tests) — is_alive, is_terminal
- Cursor tracking (5 tests) — computed property, dynamic updates
- Pending interactions (3 tests) — add, remove, re-insert
- ToInfo (4 tests) — SessionInfo, model_dump, pending interactions
- SendDecision (1 test) — error when not alive
- State serialization (2 tests) — string values
- Composition (3 tests) — state container, delegation, aliasing

### Fix 11: Test Fixes ✅ (2026-06-25)
- Fixed asyncio event loop issues in `TestRestart` tests
- Fixed missing `SessionError` import in `test_agent_tools.py`
- Updated state assertions for restart tests

### Fix 12: Removed _suppress_json_parse_errors ✅ (2026-06-25)
- Confirmed no fragile SDK patching exists; logging properly silenced via `logging.getLogger().setLevel()`

### Fix 13: Integration Tests ✅ (2026-06-25)
- Added `tests/test_sessions/test_integration.py` with 5 subprocess-based tests
- Tests cover: launch, status, list, cleanup, interrupt with real subprocesses

### Fix 14: Missing Tests Completed ✅ (2026-06-25)
- All modules now have test coverage:
  - `output_reader` - 15 tests
  - `opencode_interceptor` - 12 tests  
  - `codex_interceptor` - 15 tests
  - `prompt_http_server` - 10 tests
  - `prompt_normalizer` - 13 tests
  - `agent_tools` - 17 tests
  - `server` - covered via integration tests

### Fix 15: Low Priority Items Addressed ✅ (2026-06-25)
- `AgentConfig.session_name` - implemented field usage in AgentConfig and SessionInfo
- `--allowedTools` casing - matches Claude Code CLI (`--allowedTools`)
- Race condition in `resolve_interaction` - documented with `is_alive` guard
- `pytest-asyncio 1.4.0` - upgraded to >=0.21.0 in pyproject.toml
- Graceful shutdown - background tasks are cancelled on session cleanup

### Fix 16: Crash Auto-Recovery ✅ (2026-06-25)
- Added `AgentConfig.auto_restart` to enable automatic restart of crashed sessions
- Added `auto_restart_max_attempts` (default: 3) and `auto_restart_delay_sec` (default: 1.0)
- Session monitors crashed state and triggers `_try_auto_restart()` with backoff
- Added 4 tests for auto-restart configuration
- Crashed sessions automatically attempt restart up to max attempts with configurable delay

### Fix 17: Claude Code Interceptor Tests ✅ (2026-06-25)
- Added tests for assistant/tool event parsing
- Added tests for pause pattern detection in tool events
- Added tests for HTTP callback with AskUserQuestion options

## Test Fixes (2026-06-25)

## Dependencies

- mcp>=1.0.0 (currently 1.28.0)
- pydantic>=2.0 (currently 2.13.4)
- pyyaml>=6.0 (currently 6.0.3)
- httpx>=0.27 (currently 0.28.1)
- aiohttp>=3.9 (currently 3.14.1)
- pytest-asyncio>=0.21.0 (currently 1.4.0)

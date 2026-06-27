# SnowCLI

MCP server that orchestrates coding agent CLIs (Claude Code, Codex, OpenCode) via subprocess.

A parent agent (running on Harness/AstrBot) connects to this MCP server to control coding agents. SnowCLI handles all approval/decision interception — the parent agent's decisions are fed back into agent subprocesses transparently.

## Features

- **7 MCP tools** for agent lifecycle management (launch, decision, status, output, interrupt, cleanup, listing)
- **Multi-agent support**: Claude Code, Codex CLI, OpenCode
- **Claude Code HTTP permission callback**: Uses `--permission-prompt-tool` for reliable permission approval
- **Headless operation**: No UI needed — all interaction via MCP tools
- **Concurrent sessions**: Multiple agent sessions can run simultaneously
- **Cursor-based output**: Pagination for session stdout/stderr

## Architecture

```
Parent Agent (Harness/AstrBot)
    │
    ▼
MCP Server (FastMCP, stdio transport)
    │
    ├── launch_agent → subprocess spawn
    ├── send_decision → stdin injection
    ├── get_session_status → session state
    ├── get_session_output → stdout/stderr cursor
    ├── interrupt_session → SIGINT
    ├── cleanup_session → process terminate
    └── list_agents → agent registry
```

## Quick Start

```bash
# Install
pip install -e .

# Start the MCP server
python -m snowcli
```

## MCP Tools

| Tool | Description |
|------|-------------|
| `launch_agent` | Start a coding agent session |
| `send_decision` | Approve/deny/answer an interaction |
| `get_session_status` | Check session state |
| `get_session_output` | Read session output |
| `interrupt_session` | Pause agent mid-task |
| `cleanup_session` | Terminate a session |
| `list_agents` | List available agent types |

## Configuration

Environment variables:

| Variable | Default | Description |
|----------|---------|-------------|
| `SNOWCLI_HTTP_PROMPT_PORT` | 8765 | HTTP callback port for Claude Code |
| `SNOWCLI_PROCESS_TIMEOUT_SEC` | 600 | Max session duration |
| `SNOWCLI_IDLE_TIMEOUT_SEC` | 1800 | Idle cleanup timeout |
| `SNOWCLI_LOG_LEVEL` | info | Logging level |
| `SNOWCLI_CONFIG` | ~/.snowcli/config.yaml | Custom config path |

Optional YAML config at `~/.snowcli/config.yaml`:

```yaml
server:
  default_process_timeout_sec: 600
  default_idle_timeout_sec: 1800
  log_level: info
```

## Project Structure

```
snowcli/
├── agents/          # Agent protocol implementations
├── sessions/        # Session lifecycle & state management
├── interceptors/    # Prompt interception & HTTP callback server
├── communication/   # Subprocess I/O primitives
└── tools/           # MCP tool implementations
```

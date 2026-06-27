"""Per-agent session: subprocess lifecycle, state machine, stdout/stderr tracking."""

import asyncio
import logging
import os
import signal
import shutil
import sys
from datetime import datetime, timezone

from snowcli.sessions import models as _models

SessionState = _models.SessionState
AgentConfig = _models.AgentConfig
SessionInfo = _models.SessionInfo

logger = logging.getLogger(__name__)


class SessionError(Exception):
    """Raised when a session operation fails."""


class AgentSession:
    """Manages one coding agent subprocess and its I/O.

    Composes StateContainer (from models.py) for pure state storage.

    State machine::

        idle -> launching -> running -> (running / pending_input)
                                           |           |
                                           v           v
                                       completed   send_decision
                                           |           |
                                           v           v
                                        terminated  running
    """

    def __init__(
        self,
        session_id: str,
        agent_type_name: str,
        task: str,
        project_path: str,
        config: AgentConfig,
        agent_impl,  # AgentProtocol implementation
        session_manager=None,  # SessionManager for interaction forwarding
    ):
        self.agent_impl = agent_impl
        self._session_manager = session_manager
        self._output_readers: list[asyncio.Task] = []
        self._background_tasks: list[asyncio.Task] = []
        self._output_scan_cursor: int = 0

        # Interceptor for parsing agent output (set by manager or tool layer)
        self._interceptor = None

        # Auto-restart tracking
        self._restart_attempts: int = 0
        self._auto_restart_enabled = config.auto_restart
        self._auto_restart_max_attempts = config.auto_restart_max_attempts
        self._auto_restart_delay_sec = config.auto_restart_delay_sec

        # Pure state container (composition)
        self._state = _models.AgentSession(
            session_id=session_id,
            agent_type_name=agent_type_name,
            agent_type=agent_impl.agent_type,
            task=task,
            project_path=project_path,
            config=config,
        )

    # ── State property delegation ──────────────────────────────────

    @property
    def session_id(self) -> str:
        return self._state.session_id

    @session_id.setter
    def session_id(self, value: str) -> None:
        self._state.session_id = value

    @property
    def agent_type_name(self) -> str:
        return self._state.agent_type_name

    @agent_type_name.setter
    def agent_type_name(self, value: str) -> None:
        self._state.agent_type_name = value

    @property
    def agent_type(self) -> str:
        return self._state.agent_type

    @property
    def task(self) -> str:
        return self._state.task

    @task.setter
    def task(self, value: str) -> None:
        self._state.task = value

    @property
    def project_path(self) -> str:
        return self._state.project_path

    @project_path.setter
    def project_path(self, value: str) -> None:
        self._state.project_path = value

    @property
    def config(self) -> AgentConfig:
        return self._state.config

    @config.setter
    def config(self, value: AgentConfig) -> None:
        self._state.config = value

    @property
    def state(self) -> SessionState:
        return self._state.state

    @state.setter
    def state(self, value: SessionState | str) -> None:
        if isinstance(value, str):
            self._state.state = SessionState(value)
        else:
            self._state.state = value

    @property
    def process(self):
        return self._state.process

    @process.setter
    def process(self, value) -> None:
        self._state.process = value

    @property
    def process_pid(self) -> int | None:
        return self._state.process_pid

    @process_pid.setter
    def process_pid(self, value: int | None) -> None:
        self._state.process_pid = value

    @property
    def output_stdout(self) -> list[str]:
        return self._state.output_stdout

    @output_stdout.setter
    def output_stdout(self, value: list[str]) -> None:
        self._state.output_stdout = value

    @property
    def output_stderr(self) -> list[str]:
        return self._state.output_stderr

    @output_stderr.setter
    def output_stderr(self, value: list[str]) -> None:
        self._state.output_stderr = value

    @property
    def last_output_line_count(self) -> int:
        """Total output lines — computed on demand for accurate cursor tracking."""
        return len(self._state.output_stdout) + len(self._state.output_stderr)

    @property
    def pending_interactions(self) -> dict:
        return self._state.pending_interactions

    @pending_interactions.setter
    def pending_interactions(self, value: dict) -> None:
        self._state.pending_interactions = value

    @property
    def started_at(self) -> datetime:
        return self._state.started_at

    @started_at.setter
    def started_at(self, value: datetime) -> None:
        self._state.started_at = value

    @property
    def last_activity(self) -> datetime:
        return self._state.last_activity

    @last_activity.setter
    def last_activity(self, value: datetime) -> None:
        self._state.last_activity = value

    @property
    def error_message(self) -> str | None:
        return self._state.error_message

    @error_message.setter
    def error_message(self, value: str | None) -> None:
        self._state.error_message = value

    @property
    def _proc_handle(self):
        return self._state._proc_handle

    @_proc_handle.setter
    def _proc_handle(self, value) -> None:
        self._state._proc_handle = value

    @property
    def background_tasks(self) -> list:
        return self._state.background_tasks

    # ── Interceptor ──────────────────────────────────────────────

    def set_interceptor(self, interceptor) -> None:
        """Set the output interceptor for this agent type."""
        self._interceptor = interceptor

    # ── State machine helpers ──────────────────────────────────────

    @property
    def is_alive(self) -> bool:
        """Check if the subprocess is still running."""
        return self.process is not None and self.process.returncode is None

    @property
    def is_terminal(self) -> bool:
        return self.state in (SessionState.COMPLETED, SessionState.TERMINATED, SessionState.CRASHED)

    def transition(self, new_state: str | SessionState, *, error: str | None = None) -> None:
        """Transition to a new state."""
        old_state = self.state
        self.state = new_state  # setter normalizes to SessionState
        self.last_activity = datetime.now(timezone.utc)
        if error:
            self.error_message = error
        logger.debug("Session %s: %s -> %s", self.session_id[:8], old_state, self.state)

    # ── Subprocess lifecycle ───────────────────────────────────────

    async def launch(self) -> None:
        """Spawn the agent CLI subprocess."""
        self.transition("launching")

        try:
            cmd = await self.agent_impl.build_launch_command(
                task=self.task,
                project_path=self.project_path,
                config=self.config,
            )

            env = os.environ.copy()
            if self.config.env_overrides:
                env.update(self.config.env_overrides)

            logger.info("Launching %s session %s: %s", self.agent_type, self.session_id[:8], " ".join(cmd))

            # Detect if first command is a .cmd/.bat file (Windows only)
            # asyncio.create_subprocess_exec cannot directly execute .CMD files
            use_shell = False
            if os.name == 'nt' and cmd:
                first_cmd = cmd[0]
                full_path = shutil.which(first_cmd) or first_cmd
                if full_path.lower().endswith(('.cmd', '.bat')):
                    use_shell = True
                    logger.debug("Detected .cmd/.bat file, using shell=True: %s", full_path)

            if use_shell:
                # Use shell=True for .cmd/.bat files
                self.process = await asyncio.create_subprocess_exec(
                    *cmd,
                    stdin=asyncio.subprocess.PIPE,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                    cwd=self.project_path,
                    env=env,
                    shell=True,
                )
            else:
                self.process = await asyncio.create_subprocess_exec(
                    *cmd,
                    stdin=asyncio.subprocess.PIPE,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                    cwd=self.project_path,
                    env=env,
                )
            self.process_pid = self.process.pid

            from snowcli.communication.output_reader import start_output_readers

            self._output_readers = await start_output_readers(
                self.process,
                self.output_stdout,
                self.output_stderr,
            )

            monitor_task = asyncio.create_task(self._monitor_process())
            self._background_tasks.append(monitor_task)

            # Start interaction scanning task
            scan_task = asyncio.create_task(self._scan_for_interactions())
            self._background_tasks.append(scan_task)

            self.transition("running")

        except FileNotFoundError:
            raise SessionError(
                f"Agent binary '{self.agent_impl.binary_name}' not found. "
                "Ensure it is installed and in PATH."
            )
        except Exception as exc:
            self.transition("crashed", error=str(exc))
            raise SessionError(f"Failed to launch session: {exc}") from exc

    async def _scan_for_interactions(self) -> None:
        """Background task: scan stdout/stderr for interaction events.

        Runs while the session is alive, polling every 2 seconds for new output
        and passing it through the agent's interceptor for parsing.
        """
        while self.is_alive or self.state in (SessionState.RUNNING, SessionState.PENDING_INPUT):
            try:
                if self._interceptor:
                    all_lines = self.output_stdout + self.output_stderr
                    new_lines = all_lines[self._output_scan_cursor:]
                    self._output_scan_cursor = len(all_lines)
                    if new_lines:
                        raw_output = "\n".join(new_lines)
                        requests = await self._interceptor.parse_output(raw_output)
                        for req in requests:
                            req.session_id = self.session_id
                            req.agent_type = self.agent_type
                            if self._session_manager:
                                try:
                                    await self._session_manager.record_interaction(
                                        self.session_id, req
                                    )
                                except Exception as exc:
                                    logger.warning(
                                        "Interaction scan: record failed: %s", exc
                                    )
                await asyncio.sleep(2.0)
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.warning("Interaction scan error for session %s: %s", self.session_id[:8], exc)
                await asyncio.sleep(2.0)

    async def _monitor_process(self) -> None:
        """Monitor the subprocess and update state on termination."""
        try:
            returncode = await self.process.wait()
            self.last_activity = datetime.now(timezone.utc)

            if self.state == SessionState.PENDING_INPUT:
                self.transition("crashed", error=f"Process exited with code {returncode} while pending_input")
            elif self.state == SessionState.RUNNING:
                if returncode == 0:
                    self.transition("completed")
                else:
                    self.transition("crashed", error=f"Process exited with code {returncode}")
            elif self.state == SessionState.INTERRUPTED:
                self.transition("idle")
            else:
                self.transition("terminated")

            # Handle auto-restart for crashed sessions
            if self._auto_restart_enabled and self.state == SessionState.CRASHED:
                await self._try_auto_restart()

        except asyncio.CancelledError:
            pass
        except Exception as exc:
            logger.error("Process monitor error for session %s: %s", self.session_id[:8], exc)
            self.transition("crashed", error=str(exc))
            # Handle auto-restart for monitor errors
            if self._auto_restart_enabled and self._restart_attempts < self._auto_restart_max_attempts:
                await self._try_auto_restart()

    async def _try_auto_restart(self) -> None:
        """Try to automatically restart a crashed session."""
        if self._restart_attempts >= self._auto_restart_max_attempts:
            logger.warning(
                "Session %s reached max restart attempts (%d)",
                self.session_id[:8], self._auto_restart_max_attempts
            )
            return

        self._restart_attempts += 1
        logger.info(
            "Auto-restart attempt %d/%d for session %s",
            self._restart_attempts, self._auto_restart_max_attempts, self.session_id[:8]
        )

        # Wait before restart
        try:
            await asyncio.sleep(self._auto_restart_delay_sec)
        except asyncio.CancelledError:
            return

        # Clean up background tasks
        for task in self._background_tasks + self._output_readers:
            if not task.done():
                task.cancel()
        await asyncio.gather(
            *self._background_tasks + self._output_readers,
            return_exceptions=True,
        )
        self._background_tasks.clear()
        self._output_readers.clear()

        # Reset state and relaunch
        self.output_stdout.clear()
        self.output_stderr.clear()
        self._output_scan_cursor = 0
        self.transition("launching")
        try:
            await self.launch()
        except Exception as exc:
            logger.error("Auto-restart failed for session %s: %s", self.session_id[:8], exc)
            self.transition("crashed", error=f"Auto-restart failed: {exc}")
            # Recursively try again if under limit
            await self._try_auto_restart()

    # ── Interaction with process ───────────────────────────────────

    async def send_decision(
        self, decision: str, response: str | dict | None = None
    ) -> str:
        """Write a decision into the agent process stdin.

        Args:
            decision: "allow", "deny", or "answer"
            response: optional response text/tool result

        Returns:
            The formatted input string that was written.
        """
        if not self.is_alive:
            raise SessionError("Process is not running")

        formatted = await self.agent_impl.format_decision(decision, response)

        if self.process and self.process.stdin:
            try:
                self.process.stdin.write((formatted + "\n").encode("utf-8"))
                await self.process.stdin.drain()
                logger.debug("Decision injected into session %s: %s -> %r",
                             self.session_id[:8], decision, formatted)
            except (ConnectionResetError, BrokenPipeError, asyncio.CancelledError) as exc:
                logger.warning("Failed to inject decision into session %s: %s", self.session_id[:8], exc)
                raise SessionError(f"Failed to inject decision: {exc}")

        return formatted

    async def interrupt(self) -> None:
        """Send SIGINT/Ctrl+C to pause the agent mid-task."""
        if not self.is_alive:
            return

        logger.info("Interrupting session %s", self.session_id[:8])
        self.transition("interrupted")

        if self.process:
            if self._proc_handle:
                # Windows: use taskkill
                import subprocess as sp
                sp.Popen(
                    ["taskkill", "/PID", str(self.process.pid), "/F"],
                    creationflags=sp.CREATE_BREAK_AWAY_FROM_JOB,
                )
            else:
                try:
                    # Windows asyncio subprocess doesn't support send_signal(SIGINT);
                    # fall through to taskkill as the reliable cross-platform approach
                    if os.name == 'nt':
                        import subprocess as sp
                        sp.Popen(
                            ["taskkill", "/PID", str(self.process.pid), "/F"],
                            creationflags=sp.CREATE_BREAKAWAY_FROM_JOB,
                        )
                    else:
                        self.process.send_signal(signal.SIGINT)
                except OSError:
                    pass

    async def cleanup(self, force: bool = False) -> None:
        """Terminate the agent subprocess and clean up resources."""
        logger.info("Cleaning up session %s (force=%s)", self.session_id[:8], force)

        # Cancel background tasks
        for task in self._background_tasks + self._output_readers:
            task.cancel()
        await asyncio.gather(*self._background_tasks + self._output_readers, return_exceptions=True)

        if self.is_alive and self.process:
            if force:
                try:
                    if self._proc_handle:
                        import subprocess as sp
                        sp.Popen(["taskkill", "/PID", str(self.process.pid), "/F"])
                    else:
                        self.process.kill()
                except OSError:
                    pass
            else:
                try:
                    self.process.terminate()
                except OSError:
                    pass

            # Wait briefly for graceful shutdown
            try:
                await asyncio.wait_for(self.process.wait(), timeout=5.0)
            except (asyncio.TimeoutError, Exception):
                # Force kill if graceful shutdown failed
                if self.is_alive:
                    try:
                        if self._proc_handle:
                            import subprocess as sp
                            sp.Popen(["taskkill", "/PID", str(self.process.pid), "/F"])
                        else:
                            self.process.kill()
                    except OSError:
                        pass

        self.transition("terminated")
        self.process = None
        self.process_pid = None

    def to_info(self) -> SessionInfo:
        """Convert to a summary SessionInfo."""
        pending = [
            {
                "interaction_id": v.interaction_id,
                "type": v.request.interaction_type.value,
                "question": v.request.question_text,
                "created_at": v.created_at.isoformat(),
            }
            for v in self._state.pending_interactions.values()
        ]
        return SessionInfo(
            session_id=self.session_id,
            agent_type=self.agent_type_name,
            state=self.state,
            task=self.task,
            project_path=self.project_path,
            process_pid=self.process_pid,
            output_line_count=self.last_output_line_count,
            pending_interactions=pending,
            started_at=self.started_at,
            last_activity=self.last_activity,
            error_message=self.error_message,
            session_name=self.config.session_name,
        )

    async def restart(self) -> None:
        """Restart the agent subprocess with the same configuration.

        Only works when the session is in a terminal state
        (TERMINATED, COMPLETED, CRASHED).
        """
        if self.state not in (
            SessionState.COMPLETED,
            SessionState.TERMINATED,
            SessionState.CRASHED,
        ):
            raise SessionError(
                f"Cannot restart session in state {self.state.value}"
            )

        # Clean up any lingering background tasks
        for task in self._background_tasks + self._output_readers:
            if not task.done():
                task.cancel()
        await asyncio.gather(
            *self._background_tasks + self._output_readers,
            return_exceptions=True,
        )
        self._background_tasks.clear()
        self._output_readers.clear()

        # Reset output tracking
        self.output_stdout.clear()
        self.output_stderr.clear()
        self._output_scan_cursor = 0

        # Launch fresh subprocess
        self.transition("launching")
        await self.launch()

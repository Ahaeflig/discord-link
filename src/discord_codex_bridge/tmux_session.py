from __future__ import annotations

import shlex
import subprocess
from dataclasses import dataclass
from pathlib import Path

from .config import Settings, WorkspaceProfile


class TmuxError(RuntimeError):
    pass


@dataclass(slots=True)
class SessionStatus:
    running: bool
    session_name: str
    start_command: str
    thread_id: str | None
    active_profile: str | None
    working_directory: str | None


class TmuxSessionManager:
    def __init__(self, settings: Settings):
        self._settings = settings
        self._active_profile_name: str | None = None
        self._active_cwd: Path | None = None

    @property
    def output_log_path(self) -> Path:
        return self._settings.output_log_path

    def ensure_tmux_available(self) -> None:
        try:
            self._run_tmux("-V")
        except FileNotFoundError as exc:
            raise TmuxError("tmux is not installed or not on PATH") from exc

    def status(self) -> SessionStatus:
        running = self.is_running()
        active_profile = self._active_profile_name
        active_cwd = self._active_cwd
        if active_profile is None:
            active_profile = self._settings.default_profile.name
            active_cwd = self._settings.default_profile.cwd

        return SessionStatus(
            running=running,
            session_name=self._settings.session_name,
            start_command=self._settings.codex_start_command,
            thread_id=None,
            active_profile=active_profile,
            working_directory=str(active_cwd) if active_cwd else None,
        )

    def is_running(self) -> bool:
        result = subprocess.run(
            ["tmux", "has-session", "-t", self._settings.session_name],
            capture_output=True,
            text=True,
            check=False,
        )
        return result.returncode == 0

    def start(self, profile: WorkspaceProfile | None = None) -> bool:
        if self.is_running():
            return False

        selected_profile = profile or self._settings.default_profile
        self._active_profile_name = selected_profile.name
        self._active_cwd = selected_profile.cwd

        self._settings.runtime_dir.mkdir(parents=True, exist_ok=True)
        self.output_log_path.write_text("", encoding="utf-8")

        command_parts = shlex.split(self._settings.codex_start_command)
        if not command_parts:
            raise TmuxError("CODEX_START_COMMAND resolved to an empty command")

        run_command = (
            f"cd {shlex.quote(str(selected_profile.cwd))} && "
            f"{shlex.join(command_parts)}"
        )
        try:
            self._run_tmux(
                "new-session",
                "-d",
                "-s",
                self._settings.session_name,
                "bash",
                "-lc",
                run_command,
            )

            # Stream pane output to a log file for Discord relay.
            pipe_target = f"cat >> {shlex.quote(str(self.output_log_path))}"
            self._run_tmux(
                "pipe-pane",
                "-o",
                "-t",
                self._settings.session_name,
                pipe_target,
            )
        except TmuxError:
            self._active_profile_name = None
            self._active_cwd = None
            raise
        return True

    def stop(self) -> bool:
        if not self.is_running():
            return False
        self._run_tmux("kill-session", "-t", self._settings.session_name)
        self._active_profile_name = None
        self._active_cwd = None
        return True

    def restart(self, profile: WorkspaceProfile | None = None) -> None:
        self.stop()
        self.start(profile=profile)

    def interrupt(self) -> None:
        self._require_running()
        self._run_tmux("send-keys", "-t", self._settings.session_name, "C-c")

    def send_text(self, text: str, image_paths: list[Path] | None = None) -> None:
        self._require_running()

        payload = text
        if image_paths:
            attachment_lines = "\n".join(f"- {path}" for path in image_paths)
            payload = (
                f"{text.rstrip()}\n\n"
                "Discord attachments were saved to these local paths:\n"
                f"{attachment_lines}\n"
            )

        if not payload:
            self._run_tmux("send-keys", "-t", self._settings.session_name, "Enter")
            return

        lines = payload.splitlines()
        if not lines:
            lines = [""]

        for line in lines:
            self._run_tmux(
                "send-keys",
                "-t",
                self._settings.session_name,
                "-l",
                line,
            )
            self._run_tmux("send-keys", "-t", self._settings.session_name, "Enter")

    def capture_recent(self, start_line: int = -200) -> str:
        self._require_running()
        return self._run_tmux(
            "capture-pane",
            "-p",
            "-t",
            self._settings.session_name,
            "-S",
            str(start_line),
        ).stdout

    def _require_running(self) -> None:
        if not self.is_running():
            raise TmuxError("Session is not running")

    def _run_tmux(self, *args: str) -> subprocess.CompletedProcess[str]:
        result = subprocess.run(
            ["tmux", *args],
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode != 0:
            error = result.stderr.strip() or result.stdout.strip() or "unknown tmux error"
            raise TmuxError(f"tmux {' '.join(args)} failed: {error}")
        return result

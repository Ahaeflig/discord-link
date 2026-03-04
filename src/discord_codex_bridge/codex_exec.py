from __future__ import annotations

import json
import subprocess
import threading
from dataclasses import dataclass
from pathlib import Path

from .config import Settings, WorkspaceProfile


class CodexExecError(RuntimeError):
    pass


@dataclass(slots=True)
class ExecSessionStatus:
    running: bool
    session_name: str
    start_command: str
    thread_id: str | None
    active_profile: str | None
    working_directory: str | None


class CodexExecSessionManager:
    def __init__(self, settings: Settings):
        self._settings = settings
        self._active = False
        self._thread_id: str | None = None
        self._active_profile_name: str | None = None
        self._active_cwd: Path | None = None
        self._lock = threading.Lock()

    def status(self) -> ExecSessionStatus:
        active_profile = self._active_profile_name or self._settings.default_profile.name
        active_cwd = self._active_cwd or self._settings.default_profile.cwd
        return ExecSessionStatus(
            running=self._active,
            session_name=self._settings.session_name,
            start_command="codex exec --json",
            thread_id=self._thread_id,
            active_profile=active_profile,
            working_directory=str(active_cwd),
        )

    def is_running(self) -> bool:
        return self._active

    def start(self, profile: WorkspaceProfile | None = None) -> bool:
        if self._active:
            return False
        self._active = True
        self._thread_id = None
        selected_profile = profile or self._settings.default_profile
        self._active_profile_name = selected_profile.name
        self._active_cwd = selected_profile.cwd
        return True

    def stop(self) -> bool:
        if not self._active:
            return False
        self._active = False
        self._thread_id = None
        self._active_profile_name = None
        self._active_cwd = None
        return True

    def restart(self, profile: WorkspaceProfile | None = None) -> None:
        self.stop()
        self.start(profile=profile)

    def interrupt(self) -> None:
        raise CodexExecError("Interrupt is not supported in exec-json backend")

    def send_text(self, text: str, image_paths: list[Path] | None = None) -> str:
        if not text.strip():
            raise CodexExecError("Prompt cannot be empty")
        if not self._active:
            raise CodexExecError("Session is not running")
        if self._active_cwd is None:
            raise CodexExecError("No active workspace profile configured")

        with self._lock:
            command = self._build_command(text, image_paths=image_paths or [])
            result = subprocess.run(
                command,
                capture_output=True,
                text=True,
                check=False,
                cwd=str(self._active_cwd),
                timeout=self._settings.exec_timeout_seconds,
            )
            if result.returncode != 0:
                error = result.stderr.strip() or result.stdout.strip() or "unknown codex exec error"
                raise CodexExecError(f"codex exec failed: {error}")

            return self._parse_json_output(result.stdout)

    def _build_command(self, prompt: str, *, image_paths: list[Path]) -> list[str]:
        base = ["codex", "exec"]
        if self._thread_id:
            base.extend(["resume", self._thread_id])
        for image_path in image_paths:
            base.extend(["-i", str(image_path)])
        base.extend(["--skip-git-repo-check", "--json", prompt])
        return base

    def _parse_json_output(self, output: str) -> str:
        messages: list[str] = []

        for raw_line in output.splitlines():
            line = raw_line.strip()
            if not line or not line.startswith("{"):
                continue
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue

            event_type = event.get("type")
            if event_type == "thread.started":
                thread_id = event.get("thread_id")
                if isinstance(thread_id, str) and thread_id:
                    self._thread_id = thread_id
                continue

            if event_type == "turn.failed":
                error = event.get("error")
                message = error.get("message") if isinstance(error, dict) else None
                raise CodexExecError(message or "Codex exec turn failed")

            if event_type == "item.completed":
                item = event.get("item")
                if not isinstance(item, dict):
                    continue
                if item.get("type") == "agent_message":
                    text = item.get("text")
                    if isinstance(text, str) and text.strip():
                        messages.append(text.strip())

        if messages:
            return "\n\n".join(messages)
        return "(No assistant text returned.)"

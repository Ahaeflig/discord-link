from __future__ import annotations

import subprocess
from types import SimpleNamespace

import pytest

from discord_codex_bridge.codex_exec import CodexExecError, CodexExecSessionManager
from discord_codex_bridge.config import WorkspaceProfile


class _FakeReadable:
    def __init__(self, content: str) -> None:
        self._content = content

    def __iter__(self):
        return iter(self._content.splitlines(keepends=True))

    def read(self) -> str:
        return self._content


class _FakePopen:
    def __init__(
        self,
        *,
        stdout: str = "",
        stderr: str = "",
        returncode: int = 0,
        wait_error: subprocess.TimeoutExpired | None = None,
    ) -> None:
        self.stdout = _FakeReadable(stdout)
        self.stderr = _FakeReadable(stderr)
        self.returncode = returncode
        self._wait_error = wait_error
        self.killed = False

    def wait(self, timeout: int | None = None) -> int:
        if self._wait_error is not None and not self.killed:
            raise self._wait_error
        return self.returncode

    def kill(self) -> None:
        self.killed = True
        self.returncode = -9


def _settings(tmp_path, *, codex_start_command: str, exec_timeout_seconds: int | None):
    profile = WorkspaceProfile(name="default", cwd=tmp_path.resolve())
    return SimpleNamespace(
        default_profile=profile,
        session_name="codex-discord",
        codex_start_command=codex_start_command,
        exec_timeout_seconds=exec_timeout_seconds,
    )


def test_build_command_uses_codex_start_command_and_resume(tmp_path) -> None:
    settings = _settings(
        tmp_path,
        codex_start_command="codex -a never -s workspace-write",
        exec_timeout_seconds=120,
    )
    manager = CodexExecSessionManager(settings)
    manager.start()
    manager._thread_id = "thread-123"

    command = manager._build_command("hello", image_paths=[])

    assert command[:7] == [
        "codex",
        "-a",
        "never",
        "-s",
        "workspace-write",
        "exec",
        "resume",
    ]
    assert command[7] == "thread-123"


def test_send_text_wraps_subprocess_timeout(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    settings = _settings(tmp_path, codex_start_command="codex", exec_timeout_seconds=45)
    manager = CodexExecSessionManager(settings)
    manager.start()

    def fake_popen(*args, **kwargs):  # noqa: ANN002, ANN003
        return _FakePopen(
            wait_error=subprocess.TimeoutExpired(cmd=["codex", "exec"], timeout=45)
        )

    monkeypatch.setattr(subprocess, "Popen", fake_popen)

    with pytest.raises(CodexExecError, match="timed out after 45 seconds"):
        manager.send_text("hello")


def test_send_text_supports_disabled_timeout(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    settings = _settings(tmp_path, codex_start_command="codex", exec_timeout_seconds=None)
    manager = CodexExecSessionManager(settings)
    manager.start()

    def fake_popen(*args, **kwargs):  # noqa: ANN002, ANN003
        assert "timeout" not in kwargs
        return _FakePopen(
            stdout='{"type":"item.completed","item":{"type":"agent_message","text":"ok"}}\n'
        )

    monkeypatch.setattr(subprocess, "Popen", fake_popen)

    assert manager.send_text("hello") == "ok"


def test_send_text_streams_completed_agent_messages(
    tmp_path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = _settings(tmp_path, codex_start_command="codex", exec_timeout_seconds=None)
    manager = CodexExecSessionManager(settings)
    manager.start()

    def fake_popen(*args, **kwargs):  # noqa: ANN002, ANN003
        return _FakePopen(
            stdout=(
                '{"type":"thread.started","thread_id":"thread-123"}\n'
                '{"type":"item.completed","item":{"type":"agent_message","text":"first"}}\n'
                '{"type":"item.completed","item":{"type":"agent_message","text":"second"}}\n'
            )
        )

    monkeypatch.setattr(subprocess, "Popen", fake_popen)

    received: list[str] = []
    result = manager.send_text("hello", on_message=received.append)

    assert received == ["first", "second"]
    assert result == "first\n\nsecond"
    assert manager.status().thread_id == "thread-123"

from __future__ import annotations

import subprocess
from types import SimpleNamespace

import pytest

from discord_codex_bridge.codex_exec import CodexExecError, CodexExecSessionManager
from discord_codex_bridge.config import WorkspaceProfile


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

    def fake_run(*args, **kwargs):  # noqa: ANN002, ANN003
        raise subprocess.TimeoutExpired(cmd=["codex", "exec"], timeout=kwargs["timeout"])

    monkeypatch.setattr(subprocess, "run", fake_run)

    with pytest.raises(CodexExecError, match="timed out after 45 seconds"):
        manager.send_text("hello")


def test_send_text_supports_disabled_timeout(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    settings = _settings(tmp_path, codex_start_command="codex", exec_timeout_seconds=None)
    manager = CodexExecSessionManager(settings)
    manager.start()

    def fake_run(*args, **kwargs):  # noqa: ANN002, ANN003
        assert kwargs["timeout"] is None
        return subprocess.CompletedProcess(
            args=args[0],
            returncode=0,
            stdout='{"type":"item.completed","item":{"type":"agent_message","text":"ok"}}\n',
            stderr="",
        )

    monkeypatch.setattr(subprocess, "run", fake_run)

    assert manager.send_text("hello") == "ok"

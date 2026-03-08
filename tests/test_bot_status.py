from __future__ import annotations

from types import SimpleNamespace

from discord_codex_bridge.bot import build_status_message


def test_build_status_message_redacts_sensitive_values() -> None:
    settings = SimpleNamespace(
        bridge_backend="exec-json",
        exec_timeout_seconds=None,
        default_workspace_profile="default",
        workspace_profiles={
            "default": SimpleNamespace(cwd="/secret/workspace"),
            "alt": SimpleNamespace(cwd="/also/secret"),
        },
        system_hint_enabled=True,
        bridge_channel_ids={111, 222},
        allowed_user_ids={1, 2, 3},
        allowed_role_ids={9},
    )
    status = SimpleNamespace(
        running=True,
        session_name="codex-discord",
        start_command="codex --dangerously-bypass-approvals-and-sandbox exec --json",
        thread_id="thread-123",
        active_profile="default",
        working_directory="/secret/workspace",
    )

    message = build_status_message(
        settings,
        status,
        hint_pending=False,
        active_channel_id=999,
    )

    assert "bridge channel count: `2`" in message
    assert "allowed user count: `3`" in message
    assert "role allowlist enabled: `True`" in message
    assert "profiles: `alt, default`" in message
    assert "thread active: `True`" in message
    assert "--dangerously-bypass-approvals-and-sandbox" not in message
    assert "/secret/workspace" not in message
    assert "111" not in message
    assert "222" not in message
    assert "1, 2, 3" not in message

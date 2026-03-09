from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import discord

from discord_codex_bridge.bot import BridgeBot, SessionCog, build_status_message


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


def test_safe_defer_ignores_expired_interaction() -> None:
    async def run() -> None:
        bot = object.__new__(BridgeBot)
        interaction = SimpleNamespace(
            response=SimpleNamespace(
                is_done=Mock(return_value=False),
                defer=AsyncMock(
                    side_effect=discord.NotFound(
                        SimpleNamespace(status=404, reason="Not Found"),
                        {"code": 10062, "message": "Unknown interaction"},
                    )
                ),
            ),
            command=SimpleNamespace(qualified_name="session status"),
            channel_id=123,
            user=SimpleNamespace(id=456),
        )

        ok = await BridgeBot._safe_defer(bot, interaction)

        assert ok is False

    asyncio.run(run())


def test_safe_respond_ignores_expired_interaction() -> None:
    async def run() -> None:
        bot = object.__new__(BridgeBot)
        interaction = SimpleNamespace(
            response=SimpleNamespace(
                is_done=Mock(return_value=False),
                send_message=AsyncMock(
                    side_effect=discord.NotFound(
                        SimpleNamespace(status=404, reason="Not Found"),
                        {"code": 10062, "message": "Unknown interaction"},
                    )
                ),
            ),
            followup=SimpleNamespace(send=AsyncMock()),
            command=SimpleNamespace(qualified_name="session status"),
            channel_id=123,
            user=SimpleNamespace(id=456),
        )

        ok = await BridgeBot._safe_respond(bot, interaction, "status")

        assert ok is False
        interaction.followup.send.assert_not_awaited()

    asyncio.run(run())


def test_status_defers_before_loading_session_state() -> None:
    async def run() -> None:
        calls: list[str] = []

        async def authorize_interaction(_: object) -> bool:
            calls.append("authorize")
            return True

        async def safe_defer(_: object) -> bool:
            calls.append("defer")
            return True

        def session_status() -> SimpleNamespace:
            calls.append("status")
            return SimpleNamespace(
                running=True,
                session_name="codex-discord",
                thread_id=None,
                active_profile="default",
            )

        bot = SimpleNamespace(
            authorize_interaction=authorize_interaction,
            _safe_defer=safe_defer,
            _safe_respond=AsyncMock(),
            session=SimpleNamespace(status=session_status),
            settings=SimpleNamespace(
                bridge_backend="exec-json",
                exec_timeout_seconds=None,
                default_workspace_profile="default",
                workspace_profiles={"default": SimpleNamespace(cwd="/workspace")},
                system_hint_enabled=True,
                bridge_channel_ids={111},
                allowed_user_ids={1},
                allowed_role_ids=set(),
            ),
            _hint_pending=False,
            active_channel_id=999,
        )
        interaction = SimpleNamespace()

        cog = SessionCog(bot)
        await SessionCog.status.callback(cog, interaction)

        assert calls == ["authorize", "defer", "status"]
        bot._safe_respond.assert_awaited_once()
        message = bot._safe_respond.await_args.args[1]
        assert "running: `True`" in message
        assert "active output channel: `999`" in message

    asyncio.run(run())

from __future__ import annotations

import pytest

from discord_codex_bridge.prompting import with_discord_system_hint


def test_with_discord_system_hint_includes_user_message() -> None:
    output = with_discord_system_hint("Hello")
    assert "You are connected to a Discord bridge." in output
    assert "User message:\nHello" in output


def test_with_discord_system_hint_rejects_empty_prompt() -> None:
    with pytest.raises(ValueError):
        with_discord_system_hint("   ")

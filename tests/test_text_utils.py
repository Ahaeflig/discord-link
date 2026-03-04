from __future__ import annotations

from discord_codex_bridge.text_utils import chunk_for_discord, strip_ansi


def test_strip_ansi() -> None:
    raw = "\x1b[31merror\x1b[0m"
    assert strip_ansi(raw) == "error"


def test_strip_ansi_osc_sequence() -> None:
    raw = "\x1b]10;?\x1b\\hello"
    assert strip_ansi(raw) == "hello"


def test_chunk_for_discord_prefers_newline() -> None:
    text = "line1\nline2\nline3"
    chunks = chunk_for_discord(text, chunk_size=8)
    assert chunks == ["line1", "line2", "line3"]


def test_chunk_for_discord_hard_split() -> None:
    text = "abcdefghij"
    chunks = chunk_for_discord(text, chunk_size=4)
    assert chunks == ["abcd", "efgh", "ij"]

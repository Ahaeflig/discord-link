from __future__ import annotations

from discord_codex_bridge.media_protocol import MediaItem, extract_media_items


def test_extract_media_items_removes_block_and_collects_files() -> None:
    text = (
        "Here you go.\n"
        "```discord_media\n"
        '{"files":[{"path":"artifacts/plot.png","caption":"Latency"},"artifacts/raw.csv"]}'
        "\n```"
    )

    clean, items = extract_media_items(text)

    assert clean == "Here you go."
    assert items == [
        MediaItem(path="artifacts/plot.png", caption="Latency"),
        MediaItem(path="artifacts/raw.csv", caption=None),
    ]


def test_extract_media_items_keeps_text_on_invalid_json() -> None:
    text = "```discord_media\n{invalid-json}\n```"
    clean, items = extract_media_items(text)
    assert clean == text
    assert items == []

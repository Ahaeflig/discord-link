from __future__ import annotations

import re

# CSI (e.g. colors/cursor controls)
ANSI_CSI_RE = re.compile(r"\x1B\[[0-?]*[ -/]*[@-~]")
# OSC (e.g. terminal title/palette queries, often ends in BEL or ST)
ANSI_OSC_RE = re.compile(r"\x1B\][^\x07\x1B]*(?:\x07|\x1B\\)")
# Single-character escape sequences
ANSI_SINGLE_RE = re.compile(r"\x1B[@-Z\\-_]")


def strip_ansi(value: str) -> str:
    cleaned = ANSI_OSC_RE.sub("", value)
    cleaned = ANSI_CSI_RE.sub("", cleaned)
    cleaned = ANSI_SINGLE_RE.sub("", cleaned)
    return cleaned


def chunk_for_discord(value: str, *, chunk_size: int) -> list[str]:
    if chunk_size <= 0:
        raise ValueError("chunk_size must be > 0")

    normalized = value.replace("\r\n", "\n").replace("\r", "\n")
    if not normalized:
        return []

    chunks: list[str] = []
    while normalized:
        if len(normalized) <= chunk_size:
            chunks.append(normalized)
            break

        split_index = normalized.rfind("\n", 0, chunk_size)
        if split_index <= 0:
            split_index = chunk_size

        chunk = normalized[:split_index].rstrip("\n")
        if chunk:
            chunks.append(chunk)

        normalized = normalized[split_index:].lstrip("\n")

    return chunks

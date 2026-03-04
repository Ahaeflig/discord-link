from __future__ import annotations

import json
import re
from dataclasses import dataclass

MEDIA_BLOCK_RE = re.compile(r"```discord_media\s*(\{.*?\})\s*```", re.DOTALL)


@dataclass(frozen=True, slots=True)
class MediaItem:
    path: str
    caption: str | None = None


def extract_media_items(text: str) -> tuple[str, list[MediaItem]]:
    items: list[MediaItem] = []

    def _collect(match: re.Match[str]) -> str:
        payload = match.group(1)
        parsed = _parse_media_payload(payload)
        if parsed:
            items.extend(parsed)
            return ""
        return match.group(0)

    cleaned = MEDIA_BLOCK_RE.sub(_collect, text)
    cleaned = cleaned.strip()
    return cleaned, items


def _parse_media_payload(raw_json: str) -> list[MediaItem] | None:
    try:
        payload = json.loads(raw_json)
    except json.JSONDecodeError:
        return None

    if not isinstance(payload, dict):
        return None

    raw_files = payload.get("files")
    if not isinstance(raw_files, list):
        single_path = payload.get("path")
        if isinstance(single_path, str) and single_path.strip():
            caption = payload.get("caption")
            if isinstance(caption, str):
                return [MediaItem(path=single_path.strip(), caption=caption.strip() or None)]
            return [MediaItem(path=single_path.strip(), caption=None)]
        return None

    items: list[MediaItem] = []
    for entry in raw_files:
        if isinstance(entry, str):
            path = entry.strip()
            if path:
                items.append(MediaItem(path=path, caption=None))
            continue

        if not isinstance(entry, dict):
            continue

        raw_path = entry.get("path")
        if not isinstance(raw_path, str):
            continue
        path = raw_path.strip()
        if not path:
            continue

        raw_caption = entry.get("caption")
        caption: str | None = None
        if isinstance(raw_caption, str):
            candidate = raw_caption.strip()
            caption = candidate or None

        items.append(MediaItem(path=path, caption=caption))

    return items

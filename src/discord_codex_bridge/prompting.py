from __future__ import annotations

DEFAULT_DISCORD_SYSTEM_HINT = """
You are connected to a Discord bridge.
- Keep responses concise and readable in Discord.
- If you want the bridge to upload media/files back to Discord, output this fenced block:
```discord_media
{"files":[{"path":"artifacts/result.png","caption":"Optional caption"}]}
```
- Paths can be relative to the current workspace.
""".strip()


def with_discord_system_hint(prompt: str, *, system_hint: str = DEFAULT_DISCORD_SYSTEM_HINT) -> str:
    trimmed_prompt = prompt.strip()
    if not trimmed_prompt:
        raise ValueError("prompt cannot be empty")

    return f"{system_hint}\n\nUser message:\n{trimmed_prompt}"

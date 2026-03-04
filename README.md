# Discord Codex Bridge

A minimal, security-focused bridge that lets authorized Discord users control a dedicated Codex session from Discord.

## What it does

- Starts/stops/restarts one named Codex session.
- Relays Discord prompts and image attachments to Codex.
- Streams Codex output back into Discord.
- Restricts access with channel and user/role allowlists.
- Optionally requires TOTP (6-digit code) for sensitive actions (`start/stop/restart/interrupt`).

## Security model

- Only users in `DISCORD_ALLOWED_USER_IDS` (or roles in `DISCORD_ALLOWED_ROLE_IDS`) are allowed.
- Commands only work in `DISCORD_BRIDGE_CHANNEL_IDS`.
- Optional `CONTROL_TOTP_SECRET` adds a second factor for lifecycle controls.
- When passive bridge is enabled, every authorized message in allowed channels is forwarded.

This project intentionally does **not** expose arbitrary shell command execution via Discord.

## Backend modes

- `BRIDGE_BACKEND=tmux`:
  - Uses a live interactive Codex TUI session in tmux.
  - Can be noisy in Discord due to terminal redraw output.
- `BRIDGE_BACKEND=exec-json`:
  - Uses `codex exec --json` per prompt and posts only assistant text.
  - Keeps context by resuming the same Codex thread after `/session start`.
  - Recommended for readable Discord output.
  - `/session interrupt` is not supported in this backend.

## Workspace profiles

- Profiles are allowlisted named workspaces configured in env.
- `/session start` and `/session restart` can select a profile.
- Codex is constrained to the selected profile directory (plus any tool-level temporary paths).
- This avoids accepting arbitrary filesystem paths from Discord messages.

## Requirements

- Python 3.10+
- `uv`
- `tmux` installed on the host
- A Discord bot token
- Discord bot with:
  - `Send Messages`
  - `Read Message History`
  - `Use Application Commands`
  - `Add Reactions` (optional)

## Quick start

1. Install dependencies:

```bash
uv sync --extra dev
```

2. Copy env template and fill values:

```bash
cp .env.example .env
```

3. Start bot:

```bash
uv run discord-codex-bridge
```

If you use `direnv`:

```bash
eval "$(direnv export bash)"
uv run discord-codex-bridge
```

## Discord usage

All slash commands are under `/session`.

- `/session start [totp_code]`
- `/session start [totp_code] [profile]`
- `/session stop [totp_code]`
- `/session restart [totp_code] [profile]`
- `/session status`
- `/session interrupt [totp_code]`
- `/session send text:<prompt> [image_1] [image_2] [image_3]`

Passive bridge input (if enabled):

- Send plain messages in allowed channels (no prefix required).
- Discord image attachments are passed to Codex when using `BRIDGE_BACKEND=exec-json`.
- Requires `DISCORD_ENABLE_MESSAGE_CONTENT_INTENT=true` and enabling Message Content Intent in the Discord Developer Portal.

## Sending Media Back To Discord

Codex can ask the bridge to upload files by returning this block:

````text
```discord_media
{"files":[{"path":"artifacts/result.png","caption":"Result image"}]}
```
````

- Relative paths are resolved from the active workspace profile.
- Works with both backends; `exec-json` is recommended for cleaner output.
- On `/session start` and `/session restart`, the bridge auto-injects a one-time hint so Codex knows this format.

## Environment variables

See `.env.example` for the full list.

Required:

- `DISCORD_BOT_TOKEN`
- `DISCORD_BRIDGE_CHANNEL_IDS`
- `DISCORD_ALLOWED_USER_IDS`

Highly recommended:

- `DISCORD_COMMAND_GUILD_IDS` for instant slash command sync in your server
- `CONTROL_TOTP_SECRET` for 2FA on session lifecycle actions
- `BRIDGE_WORKSPACE_PROFILES` and `BRIDGE_DEFAULT_WORKSPACE_PROFILE` to define allowed repos
- `DISCORD_SYSTEM_HINT_ENABLED` to keep the one-time bridge protocol hint enabled

## Generate a TOTP secret

```bash
uv run generate-totp-secret
```

It prints `CONTROL_TOTP_SECRET=...` and the current 6-digit code.

## Dev commands

```bash
uv run ruff check .
uv run pytest
```

## Operational notes

- Runtime output log defaults to `.runtime/codex-pane.log`.
- One active output channel is tracked; session output is posted to the channel where you started/sent last.
- Keep your Discord server private and limit bot permissions.

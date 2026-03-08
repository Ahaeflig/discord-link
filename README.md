# Discord Codex Bridge

Control a Codex session from Discord with user/channel allowlists and optional TOTP.

## What It Does

- Starts, stops, restarts, and checks one named Codex session from Discord.
- Relays Discord prompts and image attachments to Codex.
- Restricts access to configured Discord channels plus an explicit user or role allowlist.
- Optionally requires a 6-digit TOTP code for sensitive lifecycle actions.
- Supports allowlisted workspace profiles so Discord users cannot choose arbitrary paths.

This project does not expose arbitrary shell execution over Discord. It only forwards prompts to a Codex session you configure locally.

## Security Model

- Only channels in `DISCORD_BRIDGE_CHANNEL_IDS` can control the bridge.
- Only users in `DISCORD_ALLOWED_USER_IDS` or roles in `DISCORD_ALLOWED_ROLE_IDS` are authorized.
- `CONTROL_TOTP_SECRET` adds a second factor for `/session start`, `/session stop`, `/session restart`, and `/session interrupt`.
- Workspace access is constrained to named directories from `BRIDGE_WORKSPACE_PROFILES`.
- `CODEX_START_COMMAND='codex -a never -s workspace-write'` is the recommended baseline for a shared setup.

If you make this repo public, keep the Discord server private, use the allowlists, and avoid `--dangerously-bypass-approvals-and-sandbox` unless the host is fully isolated.

## Requirements

- Python 3.10+
- `uv`
- Codex CLI installed on the host
- `tmux` if you choose `BRIDGE_BACKEND=tmux`
- A Discord bot application with a bot token

## Discord Bot Setup

Create a bot in the Discord Developer Portal and invite it with at least these permissions:

- `Send Messages`
- `Read Message History`
- `Use Application Commands`
- `Attach Files`

If you want passive message forwarding, also enable Message Content Intent in the Developer Portal and set `DISCORD_ENABLE_MESSAGE_CONTENT_INTENT=true`.

## Backend Modes

- `BRIDGE_BACKEND=exec-json`
  Cleanest option for shared/public-facing use. Each prompt runs through `codex exec --json`, and the bridge posts only assistant text back to Discord.
- `BRIDGE_BACKEND=tmux`
  Uses a live interactive Codex TUI inside tmux. This is useful if you want a persistent terminal session, but Discord output can be noisier and the host must have `tmux`.

## Quick Start

1. Install dependencies:

```bash
uv sync --extra dev
```

2. Configure env and fill in your real Discord IDs and token:

```bash
cp .env.example .env
# or use .envrc + direnv
```

3. Start bot:

```bash
eval "$(direnv export bash)"  # if you use direnv
uv run discord-codex-bridge
```

## Required Env Vars

- `DISCORD_BOT_TOKEN`
- `DISCORD_BRIDGE_CHANNEL_IDS`
- `DISCORD_ALLOWED_USER_IDS`

Useful:

- `DISCORD_COMMAND_GUILD_IDS` (faster slash command sync)
- `DISCORD_ALLOWED_ROLE_IDS` (if you want role-based access)
- `BRIDGE_BACKEND=exec-json` (recommended for clean readable output)
- `CODEX_EXEC_TIMEOUT_SECONDS=0` (recommended if prompts may run longer than 4 minutes)
- `BRIDGE_WORKSPACE_PROFILES` and `BRIDGE_DEFAULT_WORKSPACE_PROFILE`
- `CONTROL_TOTP_SECRET` (recommended for shared setups)

## Discord Usage

Slash commands are under `/session`:

- `/session start [totp_code] [profile]`
- `/session stop [totp_code]`
- `/session restart [totp_code] [profile]`
- `/session status`
- `/session interrupt [totp_code]`
- `/session send text:<prompt> [image_1] [image_2] [image_3]`

When passive bridge is enabled (`DISCORD_PASSIVE_BRIDGE_ENABLED=true`), every authorized message in allowed channels is forwarded to Codex. That requires `DISCORD_ENABLE_MESSAGE_CONTENT_INTENT=true` and Message Content Intent enabled in the Discord Developer Portal.

## OTP / TOTP (6-digit code)

If you set `CONTROL_TOTP_SECRET`, lifecycle commands require a code.

Generate a new secret once:

```bash
uv run generate-totp-secret
```

This prints:

- `CONTROL_TOTP_SECRET=<base32-secret>`
- `Current code: <6 digits>`

Get the **current** code anytime:

```bash
eval "$(direnv export bash)"
uv run python -c "import os,pyotp; print(pyotp.TOTP(os.environ['CONTROL_TOTP_SECRET']).now())"
```

Use that value in commands like:

- `/session start totp_code:123456`

## Sending Images To Codex

- In `exec-json` backend, Discord image attachments are passed to Codex as image inputs.
- In `tmux` backend, attachment file paths are provided in prompt text.

## Sending Media Back To Discord

Codex can ask the bridge to upload files by returning:

````text
```discord_media
{"files":[{"path":"artifacts/result.png","caption":"Result image"}]}
```
````

Relative paths resolve from the active workspace profile.

## Workspace Profiles

Define allowlisted workspaces. Discord users can choose only from these names; they cannot pass arbitrary filesystem paths.

- `BRIDGE_WORKSPACE_PROFILES=name1=/abs/path1,name2=/abs/path2`
- `BRIDGE_DEFAULT_WORKSPACE_PROFILE=name1`

Then select profile at start/restart via `/session ... profile:<name>`.

## Recommended Codex Command

For safer automation:

```bash
CODEX_START_COMMAND='codex -a never -s workspace-write'
```

Avoid `--dangerously-bypass-approvals-and-sandbox` unless you are in a fully isolated throwaway environment.

## Public Repo Checklist

- Do not commit `.env`, `.env.local`, `.envrc`, or generated runtime files.
- Rotate the Discord bot token before publishing if it was ever exposed outside your machine.
- Check `git log --all -p` for historical secrets before pushing a public remote.
- Keep `BRIDGE_WORKSPACE_PROFILES` narrow; do not include your home directory in a shared setup.
- Prefer `exec-json`, TOTP, explicit user allowlists, and passive bridge disabled by default.

## Dev Commands

```bash
uv run ruff check .
uv run python -m pytest
```

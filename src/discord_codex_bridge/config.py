from __future__ import annotations

import os
import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


def parse_csv_ids(raw: str | None) -> set[int]:
    if not raw:
        return set()

    values: set[int] = set()
    for token in raw.split(","):
        token = token.strip()
        if not token:
            continue
        if not token.isdigit():
            raise ValueError(f"Invalid numeric ID in list: {token!r}")
        values.add(int(token))
    return values


PROFILE_NAME_RE = re.compile(r"^[A-Za-z0-9_-]{1,40}$")


@dataclass(frozen=True, slots=True)
class WorkspaceProfile:
    name: str
    cwd: Path


def parse_workspace_profiles(
    raw: str | None,
    *,
    fallback_cwd: Path,
) -> dict[str, WorkspaceProfile]:
    if not raw:
        return {"default": WorkspaceProfile(name="default", cwd=fallback_cwd.resolve())}

    profiles: dict[str, WorkspaceProfile] = {}
    for chunk in raw.split(","):
        token = chunk.strip()
        if not token:
            continue

        if "=" not in token:
            raise ValueError(
                "Invalid BRIDGE_WORKSPACE_PROFILES entry; expected name=/absolute/path"
            )

        name, path_value = token.split("=", 1)
        name = name.strip()
        path_value = path_value.strip()

        if not PROFILE_NAME_RE.match(name):
            raise ValueError(f"Invalid workspace profile name: {name!r}")

        profile_path = Path(path_value)
        if not profile_path.is_absolute():
            raise ValueError(
                f"Workspace profile {name!r} path must be absolute: {path_value!r}"
            )
        if not profile_path.exists() or not profile_path.is_dir():
            raise ValueError(
                "Workspace profile "
                f"{name!r} path does not exist or is not a directory: {path_value!r}"
            )

        profiles[name] = WorkspaceProfile(name=name, cwd=profile_path.resolve())

    if not profiles:
        raise ValueError("BRIDGE_WORKSPACE_PROFILES has no valid entries")

    return profiles


def parse_bool(raw: str | None, *, default: bool) -> bool:
    if raw is None:
        return default
    normalized = raw.strip().lower()
    if normalized in {"1", "true", "yes", "y", "on"}:
        return True
    if normalized in {"0", "false", "no", "n", "off"}:
        return False
    raise ValueError(f"Invalid boolean value: {raw!r}")


def _require_env(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"Missing required environment variable: {name}")
    return value


def _parse_positive_float(raw: str | None, *, default: float, name: str) -> float:
    if raw is None:
        return default
    value = float(raw)
    if value <= 0:
        raise ValueError(f"{name} must be > 0")
    return value


def _parse_positive_int(raw: str | None, *, default: int, name: str) -> int:
    if raw is None:
        return default
    value = int(raw)
    if value <= 0:
        raise ValueError(f"{name} must be > 0")
    return value


def _parse_timeout_seconds(raw: str | None, *, default: int | None, name: str) -> int | None:
    if raw is None:
        return default
    value = int(raw)
    if value < 0:
        raise ValueError(f"{name} must be >= 0")
    if value == 0:
        return None
    return value


@dataclass(slots=True)
class Settings:
    discord_bot_token: str
    command_guild_ids: set[int]
    bridge_channel_ids: set[int]
    allowed_user_ids: set[int]
    allowed_role_ids: set[int]
    message_content_intent_enabled: bool
    system_hint_enabled: bool
    bridge_backend: str
    exec_timeout_seconds: int | None
    workspace_profiles: dict[str, WorkspaceProfile]
    default_workspace_profile: str
    session_name: str
    codex_start_command: str
    passive_bridge_enabled: bool
    control_totp_secret: str | None
    output_poll_interval_seconds: float
    output_chunk_chars: int
    runtime_dir: Path
    output_log_filename: str

    @property
    def output_log_path(self) -> Path:
        return self.runtime_dir / self.output_log_filename

    @property
    def default_profile(self) -> WorkspaceProfile:
        return self.workspace_profiles[self.default_workspace_profile]

    @classmethod
    def from_env(cls) -> Settings:
        load_dotenv()

        runtime_dir = Path(os.getenv("BRIDGE_RUNTIME_DIR", ".runtime")).resolve()
        workspace_profiles = parse_workspace_profiles(
            os.getenv("BRIDGE_WORKSPACE_PROFILES"),
            fallback_cwd=Path.cwd(),
        )
        default_profile_name = os.getenv("BRIDGE_DEFAULT_WORKSPACE_PROFILE", "default").strip()

        settings = cls(
            discord_bot_token=_require_env("DISCORD_BOT_TOKEN"),
            command_guild_ids=parse_csv_ids(os.getenv("DISCORD_COMMAND_GUILD_IDS")),
            bridge_channel_ids=parse_csv_ids(_require_env("DISCORD_BRIDGE_CHANNEL_IDS")),
            allowed_user_ids=parse_csv_ids(_require_env("DISCORD_ALLOWED_USER_IDS")),
            allowed_role_ids=parse_csv_ids(os.getenv("DISCORD_ALLOWED_ROLE_IDS")),
            message_content_intent_enabled=parse_bool(
                os.getenv("DISCORD_ENABLE_MESSAGE_CONTENT_INTENT"),
                default=False,
            ),
            system_hint_enabled=parse_bool(
                os.getenv("DISCORD_SYSTEM_HINT_ENABLED"),
                default=True,
            ),
            bridge_backend=os.getenv("BRIDGE_BACKEND", "tmux").strip().lower(),
            exec_timeout_seconds=_parse_timeout_seconds(
                os.getenv("CODEX_EXEC_TIMEOUT_SECONDS"),
                default=None,
                name="CODEX_EXEC_TIMEOUT_SECONDS",
            ),
            workspace_profiles=workspace_profiles,
            default_workspace_profile=default_profile_name,
            session_name=os.getenv("CODEX_SESSION_NAME", "codex-discord"),
            codex_start_command=os.getenv("CODEX_START_COMMAND", "codex").strip(),
            passive_bridge_enabled=parse_bool(
                os.getenv("DISCORD_PASSIVE_BRIDGE_ENABLED"),
                default=True,
            ),
            control_totp_secret=(os.getenv("CONTROL_TOTP_SECRET") or None),
            output_poll_interval_seconds=_parse_positive_float(
                os.getenv("OUTPUT_POLL_INTERVAL_SECONDS"),
                default=1.0,
                name="OUTPUT_POLL_INTERVAL_SECONDS",
            ),
            output_chunk_chars=_parse_positive_int(
                os.getenv("OUTPUT_CHUNK_CHARS"),
                default=1500,
                name="OUTPUT_CHUNK_CHARS",
            ),
            runtime_dir=runtime_dir,
            output_log_filename=os.getenv("OUTPUT_LOG_FILENAME", "codex-pane.log"),
        )

        if not settings.codex_start_command:
            raise RuntimeError("CODEX_START_COMMAND cannot be empty")

        if settings.bridge_backend not in {"tmux", "exec-json"}:
            raise RuntimeError("BRIDGE_BACKEND must be either 'tmux' or 'exec-json'")
        if settings.default_workspace_profile not in settings.workspace_profiles:
            raise RuntimeError(
                "BRIDGE_DEFAULT_WORKSPACE_PROFILE is not present in BRIDGE_WORKSPACE_PROFILES"
            )

        return settings


def sorted_ids(values: Iterable[int]) -> list[int]:
    return sorted(values)

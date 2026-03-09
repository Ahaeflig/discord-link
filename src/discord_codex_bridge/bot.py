from __future__ import annotations

import asyncio
import contextlib
import logging
import shutil
import uuid
from dataclasses import dataclass
from pathlib import Path

import discord
from discord import app_commands
from discord.ext import commands

from .codex_exec import CodexExecError, CodexExecSessionManager
from .config import Settings, WorkspaceProfile
from .media_protocol import MediaItem, extract_media_items
from .prompting import with_discord_system_hint
from .security import is_user_allowed, verify_totp_if_enabled
from .text_utils import chunk_for_discord, strip_ansi
from .tmux_session import TmuxError, TmuxSessionManager

log = logging.getLogger(__name__)
SESSION_ERRORS = (TmuxError, CodexExecError)


@dataclass(slots=True)
class AuthContext:
    user_id: int
    role_ids: set[int]
    channel_id: int


def build_status_message(
    settings: Settings,
    status: object,
    *,
    hint_pending: bool,
    active_channel_id: int | None,
) -> str:
    profile_names = ", ".join(sorted(settings.workspace_profiles))
    return (
        f"running: `{getattr(status, 'running', None)}`\n"
        f"backend: `{settings.bridge_backend}`\n"
        f"exec timeout seconds: `{settings.exec_timeout_seconds}`\n"
        f"session: `{getattr(status, 'session_name', None)}`\n"
        f"thread active: `{bool(getattr(status, 'thread_id', None))}`\n"
        f"active profile: `{getattr(status, 'active_profile', None)}`\n"
        f"default profile: `{settings.default_workspace_profile}`\n"
        f"profiles: `{profile_names}`\n"
        f"system hint enabled: `{settings.system_hint_enabled}`\n"
        f"system hint pending: `{hint_pending}`\n"
        f"active output channel: `{active_channel_id}`\n"
        f"bridge channel count: `{len(settings.bridge_channel_ids)}`\n"
        f"allowed user count: `{len(settings.allowed_user_ids)}`\n"
        f"role allowlist enabled: `{bool(settings.allowed_role_ids)}`"
    )


class SessionCog(
    commands.GroupCog,
    group_name="session",
    group_description="Control Codex session",
):
    def __init__(self, bot: BridgeBot):
        self.bot = bot

    @app_commands.command(name="start", description="Start a fresh Codex session")
    @app_commands.describe(
        totp_code="Required if CONTROL_TOTP_SECRET is configured",
        profile="Workspace profile name (optional)",
    )
    async def start(
        self,
        interaction: discord.Interaction,
        totp_code: str | None = None,
        profile: str | None = None,
    ) -> None:
        if not await self.bot.authorize_interaction(
            interaction,
            requires_control_totp=True,
            totp_code=totp_code,
        ):
            return

        try:
            selected_profile = self.bot.resolve_profile(profile)
        except ValueError as exc:
            await self.bot._safe_respond(interaction, str(exc))
            return

        if not await self.bot._safe_defer(interaction):
            return
        try:
            started = await asyncio.to_thread(self.bot.session.start, selected_profile)
        except SESSION_ERRORS as exc:
            await self.bot._safe_respond(interaction, f"Start failed: {exc}")
            return

        if started:
            self.bot.active_channel_id = interaction.channel_id
            self.bot._hint_pending = self.bot.settings.system_hint_enabled
            if self.bot.is_tmux_backend:
                self.bot.reset_output_offset()
            await self.bot._safe_respond(
                interaction,
                (
                    f"Session `{self.bot.settings.session_name}` started in this channel "
                    f"with profile `{selected_profile.name}`."
                ),
            )
            return

        self.bot.active_channel_id = interaction.channel_id
        if self.bot.is_tmux_backend:
            self.bot.seek_output_to_end()
        current_status = await asyncio.to_thread(self.bot.session.status)
        current_profile = getattr(current_status, "active_profile", None)
        await self.bot._safe_respond(
            interaction,
            (
                f"Session `{self.bot.settings.session_name}` is already running. "
                f"Current profile is `{current_profile}`. "
                "Attached this channel to live output."
            ),
        )

    @app_commands.command(name="stop", description="Stop the active Codex session")
    @app_commands.describe(totp_code="Required if CONTROL_TOTP_SECRET is configured")
    async def stop(self, interaction: discord.Interaction, totp_code: str | None = None) -> None:
        if not await self.bot.authorize_interaction(
            interaction,
            requires_control_totp=True,
            totp_code=totp_code,
        ):
            return

        if not await self.bot._safe_defer(interaction):
            return
        try:
            stopped = await asyncio.to_thread(self.bot.session.stop)
        except SESSION_ERRORS as exc:
            await self.bot._safe_respond(interaction, f"Stop failed: {exc}")
            return

        if stopped:
            self.bot._hint_pending = False
            await self.bot._safe_respond(interaction, "Session stopped.")
            return

        await self.bot._safe_respond(interaction, "Session was not running.")

    @app_commands.command(name="restart", description="Stop and start a clean Codex session")
    @app_commands.describe(
        totp_code="Required if CONTROL_TOTP_SECRET is configured",
        profile="Workspace profile name (optional)",
    )
    async def restart(
        self,
        interaction: discord.Interaction,
        totp_code: str | None = None,
        profile: str | None = None,
    ) -> None:
        if not await self.bot.authorize_interaction(
            interaction,
            requires_control_totp=True,
            totp_code=totp_code,
        ):
            return

        try:
            selected_profile = self.bot.resolve_profile(profile)
        except ValueError as exc:
            await self.bot._safe_respond(interaction, str(exc))
            return

        if not await self.bot._safe_defer(interaction):
            return
        try:
            await asyncio.to_thread(self.bot.session.restart, selected_profile)
        except SESSION_ERRORS as exc:
            await self.bot._safe_respond(interaction, f"Restart failed: {exc}")
            return

        self.bot.active_channel_id = interaction.channel_id
        self.bot._hint_pending = self.bot.settings.system_hint_enabled
        if self.bot.is_tmux_backend:
            self.bot.reset_output_offset()
        await self.bot._safe_respond(
            interaction,
            f"Session restarted with profile `{selected_profile.name}`.",
        )

    @app_commands.command(name="status", description="Check Codex session status")
    async def status(self, interaction: discord.Interaction) -> None:
        if not await self.bot.authorize_interaction(interaction):
            return

        if not await self.bot._safe_defer(interaction):
            return
        status = await asyncio.to_thread(self.bot.session.status)
        body = build_status_message(
            self.bot.settings,
            status,
            hint_pending=self.bot._hint_pending,
            active_channel_id=self.bot.active_channel_id,
        )
        await self.bot._safe_respond(interaction, body)

    @app_commands.command(name="interrupt", description="Send Ctrl-C to the Codex session")
    @app_commands.describe(totp_code="Required if CONTROL_TOTP_SECRET is configured")
    async def interrupt(
        self,
        interaction: discord.Interaction,
        totp_code: str | None = None,
    ) -> None:
        if not await self.bot.authorize_interaction(
            interaction,
            requires_control_totp=True,
            totp_code=totp_code,
        ):
            return

        try:
            await asyncio.to_thread(self.bot.session.interrupt)
        except SESSION_ERRORS as exc:
            await self.bot._safe_respond(interaction, f"Interrupt failed: {exc}")
            return

        await self.bot._safe_respond(interaction, "Sent Ctrl-C.")

    @app_commands.command(name="send", description="Send one prompt line into Codex")
    @app_commands.describe(
        text="Text to send to Codex",
        image_1="Optional image attachment",
        image_2="Optional image attachment",
        image_3="Optional image attachment",
    )
    async def send(
        self,
        interaction: discord.Interaction,
        text: str,
        image_1: discord.Attachment | None = None,
        image_2: discord.Attachment | None = None,
        image_3: discord.Attachment | None = None,
    ) -> None:
        if not await self.bot.authorize_interaction(interaction):
            return

        attachments = [item for item in [image_1, image_2, image_3] if item is not None]

        if not await self.bot._safe_defer(interaction):
            return
        try:
            await self.bot.forward_prompt(
                text=text,
                attachments=attachments,
                stream_channel=interaction.channel if self.bot.is_exec_backend else None,
            )
        except SESSION_ERRORS as exc:
            await self.bot._safe_respond(interaction, f"Send failed: {exc}")
            return

        self.bot.active_channel_id = interaction.channel_id
        await self.bot._safe_respond(interaction, "Prompt sent.")


class BridgeBot(commands.Bot):
    def __init__(
        self,
        settings: Settings,
        session: TmuxSessionManager | CodexExecSessionManager,
    ):
        intents = discord.Intents.default()
        intents.guilds = True
        intents.messages = True
        intents.message_content = settings.message_content_intent_enabled

        super().__init__(command_prefix="!", intents=intents)

        self.settings = settings
        self.session = session
        self.active_channel_id: int | None = None
        self._output_task: asyncio.Task[None] | None = None
        self._output_offset = 0
        self._hint_pending = False
        self._forward_lock = asyncio.Lock()

    @property
    def is_tmux_backend(self) -> bool:
        return self.settings.bridge_backend == "tmux"

    @property
    def is_exec_backend(self) -> bool:
        return self.settings.bridge_backend == "exec-json"

    def resolve_profile(self, requested_name: str | None) -> WorkspaceProfile:
        profile_name = (requested_name or self.settings.default_workspace_profile).strip()
        profile = self.settings.workspace_profiles.get(profile_name)
        if profile:
            return profile

        options = ", ".join(sorted(self.settings.workspace_profiles))
        raise ValueError(f"Unknown profile `{profile_name}`. Available profiles: {options}")

    async def setup_hook(self) -> None:
        await self.add_cog(SessionCog(self))

        if self.settings.command_guild_ids:
            sync_failures: list[int] = []
            for guild_id in self.settings.command_guild_ids:
                guild = discord.Object(id=guild_id)
                try:
                    self.tree.copy_global_to(guild=guild)
                    await self.tree.sync(guild=guild)
                    log.info("Synced slash commands to guild=%s", guild_id)
                except discord.Forbidden:
                    sync_failures.append(guild_id)
                    log.warning(
                        "Skipping slash sync for guild=%s due to Missing Access (403). "
                        "Check bot membership, guild ID, and invite scopes.",
                        guild_id,
                    )
                except discord.HTTPException:
                    sync_failures.append(guild_id)
                    log.exception("Failed to sync slash commands to guild=%s", guild_id)

            if sync_failures:
                log.warning(
                    "Slash command sync failed for guild IDs: %s",
                    ", ".join(str(guild_id) for guild_id in sorted(sync_failures)),
                )
        else:
            try:
                await self.tree.sync()
                log.info("Synced global slash commands")
            except discord.HTTPException:
                log.exception("Failed to sync global slash commands; continuing startup")

        if self.is_tmux_backend:
            self._output_task = asyncio.create_task(self._output_loop(), name="bridge-output-loop")

    async def close(self) -> None:
        if self._output_task:
            self._output_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._output_task

        await super().close()

    async def on_ready(self) -> None:
        log.info("Logged in as %s (%s)", self.user, self.user.id if self.user else "?")
        if (
            self.settings.passive_bridge_enabled
            and not self.settings.message_content_intent_enabled
        ):
            log.warning(
                "Passive bridge is enabled but DISCORD_ENABLE_MESSAGE_CONTENT_INTENT=false. "
                "Use slash command `/session send` or enable the message content intent."
            )
        joined_guild_ids = {guild.id for guild in self.guilds}
        joined_guilds = ", ".join(f"{guild.name}({guild.id})" for guild in self.guilds) or "none"
        log.info("Bot can see guilds: %s", joined_guilds)

        missing_guild_ids = self.settings.command_guild_ids - joined_guild_ids
        if missing_guild_ids:
            log.warning(
                "Configured DISCORD_COMMAND_GUILD_IDS not visible to bot: %s",
                ", ".join(str(guild_id) for guild_id in sorted(missing_guild_ids)),
            )
        log.info(
            "Workspace profiles: %s (default=%s)",
            ", ".join(
                f"{name}={profile.cwd}"
                for name, profile in sorted(self.settings.workspace_profiles.items())
            ),
            self.settings.default_workspace_profile,
        )
        log.info(
            "Bridge backend: %s (exec timeout seconds=%s)",
            self.settings.bridge_backend,
            self.settings.exec_timeout_seconds,
        )
        log.info("System hint enabled: %s", self.settings.system_hint_enabled)

    async def on_message(self, message: discord.Message) -> None:
        if not self.settings.message_content_intent_enabled:
            return
        if not self.settings.passive_bridge_enabled:
            return
        if message.author.bot:
            return
        if message.channel.id not in self.settings.bridge_channel_ids:
            return

        context = AuthContext(
            user_id=message.author.id,
            role_ids=_role_ids_from_message(message),
            channel_id=message.channel.id,
        )
        auth = self._authorize_context(context)
        if not auth[0]:
            return

        payload = (message.content or "").strip()
        attachments = list(message.attachments)
        if not payload and not attachments:
            return

        try:
            await self.forward_prompt(
                text=payload,
                attachments=attachments,
                stream_channel=message.channel if self.is_exec_backend else None,
            )
        except SESSION_ERRORS as exc:
            error_text = str(exc).strip() or "unknown error"
            if "not running" in error_text.lower():
                reply_text = "Codex session is not running. Use `/session start`."
            else:
                reply_text = f"Send failed: {error_text}"
            await message.reply(reply_text, mention_author=False)
            return

        self.active_channel_id = message.channel.id

    async def authorize_interaction(
        self,
        interaction: discord.Interaction,
        *,
        requires_control_totp: bool = False,
        totp_code: str | None = None,
    ) -> bool:
        context = AuthContext(
            user_id=interaction.user.id,
            role_ids=_role_ids_from_interaction(interaction),
            channel_id=interaction.channel_id or 0,
        )
        allowed, reason = self._authorize_context(context)
        if not allowed:
            await self._safe_respond(interaction, reason or "Unauthorized")
            return False

        if requires_control_totp:
            totp_check = verify_totp_if_enabled(self.settings, totp_code)
            if not totp_check.allowed:
                await self._safe_respond(
                    interaction,
                    totp_check.reason or "TOTP verification failed",
                )
                return False

        return True

    def reset_output_offset(self) -> None:
        self._output_offset = 0

    def seek_output_to_end(self) -> None:
        if not self.is_tmux_backend:
            self._output_offset = 0
            return

        try:
            self._output_offset = self.tmux_manager.output_log_path.stat().st_size
        except FileNotFoundError:
            self._output_offset = 0

    @property
    def tmux_manager(self) -> TmuxSessionManager:
        if isinstance(self.session, TmuxSessionManager):
            return self.session
        raise RuntimeError("tmux manager is unavailable in exec-json backend")

    async def forward_prompt(
        self,
        *,
        text: str,
        attachments: list[discord.Attachment],
        stream_channel: discord.abc.Messageable | None = None,
    ) -> str | None:
        async with self._forward_lock:
            payload = text.strip()
            if not payload and attachments:
                payload = "Please analyze the attached image(s) and respond."
            if not payload:
                raise CodexExecError("Prompt cannot be empty")

            include_hint = self.settings.system_hint_enabled and self._hint_pending
            if include_hint:
                payload = with_discord_system_hint(payload)

            downloaded_files = await self._download_attachments(attachments)
            try:
                response = await self._forward_payload(
                    payload,
                    downloaded_files,
                    stream_channel=stream_channel,
                )
            finally:
                self._cleanup_downloaded_files(downloaded_files)

            if include_hint:
                self._hint_pending = False
            return response

    async def _forward_payload(
        self,
        payload: str,
        downloaded_files: list[Path],
        *,
        stream_channel: discord.abc.Messageable | None,
    ) -> str | None:
        if not self.is_exec_backend or stream_channel is None:
            return await asyncio.to_thread(
                self.session.send_text,
                payload,
                downloaded_files,
            )

        queue: asyncio.Queue[str | None] = asyncio.Queue()
        loop = asyncio.get_running_loop()

        def on_message(message: str) -> None:
            loop.call_soon_threadsafe(queue.put_nowait, message)

        def run_stream() -> str:
            try:
                return self.session.send_text(
                    payload,
                    downloaded_files,
                    on_message,
                )
            finally:
                loop.call_soon_threadsafe(queue.put_nowait, None)

        async def drain_messages() -> None:
            while True:
                message = await queue.get()
                if message is None:
                    return
                await self.send_clean_output(stream_channel, message)

        drain_task = asyncio.create_task(drain_messages())
        try:
            response = await asyncio.to_thread(run_stream)
            await drain_task
            return response
        except Exception:
            await drain_task
            raise

    async def _download_attachments(self, attachments: list[discord.Attachment]) -> list[Path]:
        if not attachments:
            return []

        batch_dir = self.settings.runtime_dir / "discord-input" / uuid.uuid4().hex
        batch_dir.mkdir(parents=True, exist_ok=True)

        downloaded: list[Path] = []
        for index, attachment in enumerate(attachments, start=1):
            safe_name = Path(attachment.filename or f"attachment-{index}").name
            target_path = batch_dir / f"{index:02d}-{safe_name}"
            await attachment.save(target_path)
            downloaded.append(target_path)

        return downloaded

    def _cleanup_downloaded_files(self, paths: list[Path]) -> None:
        if not paths:
            return
        batch_dir = paths[0].parent
        with contextlib.suppress(Exception):
            shutil.rmtree(batch_dir, ignore_errors=True)

    async def _safe_defer(
        self,
        interaction: discord.Interaction,
        *,
        ephemeral: bool = True,
    ) -> bool:
        if interaction.response.is_done():
            return True

        try:
            await interaction.response.defer(ephemeral=ephemeral)
        except discord.NotFound:
            self._log_expired_interaction(interaction, action="defer")
            return False
        except discord.HTTPException:
            log.exception(
                "Failed to defer interaction for command=%s channel=%s user=%s",
                getattr(getattr(interaction, "command", None), "qualified_name", None),
                interaction.channel_id,
                getattr(interaction.user, "id", None),
            )
            return False
        return True

    async def _safe_respond(self, interaction: discord.Interaction, text: str) -> bool:
        try:
            if interaction.response.is_done():
                await interaction.followup.send(text, ephemeral=True)
            else:
                await interaction.response.send_message(text, ephemeral=True)
        except discord.NotFound:
            self._log_expired_interaction(interaction, action="respond")
            return False
        except discord.HTTPException:
            log.exception(
                "Failed to send interaction response for command=%s channel=%s user=%s",
                getattr(getattr(interaction, "command", None), "qualified_name", None),
                interaction.channel_id,
                getattr(interaction.user, "id", None),
            )
            return False
        return True

    def _log_expired_interaction(self, interaction: discord.Interaction, *, action: str) -> None:
        log.warning(
            "Dropped interaction %s for command=%s channel=%s user=%s: interaction expired",
            action,
            getattr(getattr(interaction, "command", None), "qualified_name", None),
            interaction.channel_id,
            getattr(interaction.user, "id", None),
        )

    def _authorize_context(self, context: AuthContext) -> tuple[bool, str | None]:
        check = is_user_allowed(
            user_id=context.user_id,
            role_ids=context.role_ids,
            channel_id=context.channel_id,
            settings=self.settings,
        )
        return check.allowed, check.reason

    async def _output_loop(self) -> None:
        while True:
            await asyncio.sleep(self.settings.output_poll_interval_seconds)

            if not self.active_channel_id:
                continue
            if not self.tmux_manager.is_running():
                continue

            payload = await asyncio.to_thread(self._read_output_delta)
            if not payload:
                continue

            clean = strip_ansi(payload).strip("\n")
            if not clean:
                continue

            channel = self.get_channel(self.active_channel_id)
            if channel is None:
                try:
                    channel = await self.fetch_channel(self.active_channel_id)
                except discord.DiscordException:
                    log.exception("Failed to resolve channel id=%s", self.active_channel_id)
                    continue

            if not isinstance(channel, discord.TextChannel | discord.Thread):
                continue

            try:
                await self.send_clean_output(channel, clean)
            except discord.DiscordException:
                log.exception("Failed to send output to channel id=%s", self.active_channel_id)

    async def send_clean_output(
        self,
        channel: discord.abc.Messageable | None,
        text: str,
    ) -> None:
        if channel is None:
            return

        clean = strip_ansi(text).strip("\n")
        message_text, media_items = extract_media_items(clean)

        if message_text:
            for chunk in chunk_for_discord(
                message_text,
                chunk_size=self.settings.output_chunk_chars,
            ):
                await channel.send(f"```text\n{chunk}\n```")

        if media_items:
            status = await asyncio.to_thread(self.session.status)
            raw_base_dir = getattr(status, "working_directory", "")
            base_dir = Path(raw_base_dir).resolve() if raw_base_dir else Path.cwd().resolve()
            for media_item in media_items:
                await self._send_media_item(channel, media_item, base_dir)

    async def _send_media_item(
        self,
        channel: discord.abc.Messageable,
        media_item: MediaItem,
        base_dir: Path,
    ) -> None:
        path = Path(media_item.path)
        if not path.is_absolute():
            path = base_dir / path

        candidate = path.resolve()
        if not candidate.exists() or not candidate.is_file():
            await channel.send(f"Media path not found: `{candidate}`")
            return

        try:
            await channel.send(content=media_item.caption, file=discord.File(candidate))
        except discord.DiscordException:
            log.exception("Failed to upload media file path=%s", candidate)
            await channel.send(f"Failed to upload media: `{candidate}`")

    def _read_output_delta(self) -> str:
        path: Path = self.tmux_manager.output_log_path
        if not path.exists():
            return ""

        size = path.stat().st_size
        if size < self._output_offset:
            self._output_offset = 0

        with path.open("rb") as handle:
            handle.seek(self._output_offset)
            delta = handle.read()
            self._output_offset = handle.tell()

        return delta.decode("utf-8", errors="replace")


def _role_ids_from_interaction(interaction: discord.Interaction) -> set[int]:
    if isinstance(interaction.user, discord.Member):
        return {role.id for role in interaction.user.roles}
    return set()


def _role_ids_from_message(message: discord.Message) -> set[int]:
    if isinstance(message.author, discord.Member):
        return {role.id for role in message.author.roles}
    return set()

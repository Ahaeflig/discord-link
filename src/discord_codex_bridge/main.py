from __future__ import annotations

import logging

from .bot import BridgeBot
from .codex_exec import CodexExecSessionManager
from .config import Settings
from .tmux_session import TmuxError, TmuxSessionManager


def configure_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
    )


def main() -> None:
    configure_logging()
    settings = Settings.from_env()

    if settings.bridge_backend == "tmux":
        session = TmuxSessionManager(settings)
        try:
            session.ensure_tmux_available()
        except TmuxError as exc:
            raise SystemExit(f"Cannot start bridge: {exc}") from exc
    else:
        session = CodexExecSessionManager(settings)

    bot = BridgeBot(settings=settings, session=session)
    bot.run(settings.discord_bot_token, log_handler=None)


if __name__ == "__main__":
    main()

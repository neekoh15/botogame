"""Entry point: start the session, enter the universe and supervise it until Ctrl+C."""

import argparse
import asyncio
import logging
import sys

from ogame_bot.config import ConfigError, Settings, load_settings
from ogame_bot.gameforge import AccountNotFoundError, NotAuthenticatedError, WrongUniverseError
from ogame_bot.session import SessionManager
from ogame_bot.supervisor import supervise

log = logging.getLogger("ogame_bot")


def _build_parser() -> argparse.ArgumentParser:
    return argparse.ArgumentParser(
        prog="ogame_bot",
        description="OGame bot: controls your Chrome profile and keeps the session alive.",
    )


async def _run(settings: Settings) -> None:
    session = SessionManager(settings)
    try:
        await session.start()
        await supervise(session, settings.check_interval)
    finally:
        await session.close()


def main(argv: list[str] | None = None) -> int:
    _build_parser().parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    try:
        settings = load_settings()
        asyncio.run(_run(settings))
    except KeyboardInterrupt:
        log.info("Detenido por el usuario")
    except (
        ConfigError,
        NotAuthenticatedError,
        AccountNotFoundError,
        WrongUniverseError,
    ) as error:
        log.error("%s", error)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

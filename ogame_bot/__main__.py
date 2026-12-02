"""Entry point: start the session, enter the universe and supervise it until Ctrl+C."""

import argparse
import asyncio
import logging
import sys

from ogame_bot.config import ConfigError, Settings, load_settings
from ogame_bot.gameforge import AccountNotFoundError, NotAuthenticatedError
from ogame_bot.session import SessionManager

log = logging.getLogger("ogame_bot")


def _build_parser() -> argparse.ArgumentParser:
    return argparse.ArgumentParser(
        prog="ogame_bot",
        description="OGame bot: controls your Chrome profile and keeps the session alive.",
    )


async def _supervise(session: SessionManager, interval: float) -> None:
    while True:
        await session.ensure_session()
        await asyncio.sleep(interval)


async def _run(settings: Settings) -> None:
    session = SessionManager(settings)
    await session.start()
    try:
        await _supervise(session, settings.check_interval)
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
    except (ConfigError, NotAuthenticatedError, AccountNotFoundError) as error:
        log.error("%s", error)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

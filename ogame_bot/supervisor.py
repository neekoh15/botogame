"""Keeps the session alive, retrying transient failures and stopping on auth problems."""

import asyncio
import logging

from playwright.async_api import Error as PlaywrightError

from ogame_bot.session import GameforgeApiError, SessionManager

log = logging.getLogger(__name__)


def is_recoverable(error: BaseException) -> bool:
    """True for transient failures worth retrying; False for auth/account/config/bugs."""
    return isinstance(error, PlaywrightError | GameforgeApiError)


async def supervise(session: SessionManager, interval: float) -> None:
    """Check the session every `interval` seconds; re-raise anything not recoverable."""
    while True:
        try:
            await session.ensure_session()
        except Exception as error:
            if not is_recoverable(error):
                raise
            log.warning("Fallo transitorio (%s); reintento en %ss", type(error).__name__, interval)
        await asyncio.sleep(interval)

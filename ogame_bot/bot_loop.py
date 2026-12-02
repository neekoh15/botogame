"""The bot loop: each tick advances the account's paths and standing orders, then sends
expeditions, and sleeps until the next useful moment.

Pure orchestration: the runner, the expedition dispatcher, the session, the clock and the sleep
are injected, so it runs without a browser.
"""

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable, Iterable
from typing import Protocol

from playwright.async_api import Error as PlaywrightError

from ogame_bot.domain.account import Account
from ogame_bot.domain.expeditions import SentExpedition
from ogame_bot.domain.path_runner import TickResult
from ogame_bot.game.errors import TokenError
from ogame_bot.gameforge import AccountNotFoundError, NotAuthenticatedError, WrongUniverseError

log = logging.getLogger(__name__)

DEFAULT_SLEEP_SECONDS = 60.0
MIN_SLEEP_SECONDS = 5.0
SESSION_ERRORS = (TokenError, PlaywrightError)
"""Failures that mean the session or page was lost: re-ensure the session and retry once."""
FATAL_ERRORS = (NotAuthenticatedError, WrongUniverseError, AccountNotFoundError)
"""Auth and account problems a retry cannot fix: the bot stops and `__main__` exits 1."""
MAX_MESSAGE_CHARS = 200


def next_sleep(finishes_in: Iterable[float]) -> float:
    """Seconds to sleep: the soonest queue end, at most `DEFAULT_SLEEP_SECONDS`, raised to
    `MIN_SLEEP_SECONDS`. Nothing queued sleeps `DEFAULT_SLEEP_SECONDS`."""
    wait = min((*finishes_in, DEFAULT_SLEEP_SECONDS))
    return max(MIN_SLEEP_SECONDS, wait)


def queue_ends(account: Account) -> list[float]:
    """Seconds until each running job of the account finishes, as of the last refresh."""
    return [job.finishes_in for planet in account.planets.values() for job in planet.queued_jobs()]


def _short(error: BaseException) -> str:
    return str(error).splitlines()[0][:MAX_MESSAGE_CHARS] if str(error) else ""


class PathRunner(Protocol):
    """`AccountRunner`: refreshes the account, runs standing orders and path jobs."""

    async def advance(self, now: float) -> TickResult:
        """One tick at `now`."""
        ...


class ExpeditionSender(Protocol):
    """`ExpeditionDispatcher`: fills the free expedition slots."""

    async def advance(self) -> tuple[SentExpedition, ...]:
        """Send what the free slots allow."""
        ...


class SessionEnsurer(Protocol):
    """`SessionManager`: puts the browser back inside the universe."""

    async def ensure_session(self) -> object:
        """Log in again if the session dropped."""
        ...


class BotLoop:
    """Runs ticks forever. A failing tick is logged and never stops the loop."""

    def __init__(
        self,
        runner: PathRunner,
        expeditions: ExpeditionSender,
        session: SessionEnsurer,
        queue_ends: Callable[[], Iterable[float]],
        *,
        clock: Callable[[], float] = time.time,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self._runner = runner
        self._expeditions = expeditions
        self._session = session
        self._queue_ends = queue_ends
        self._clock = clock
        self._sleep = sleep

    async def run(self) -> None:
        """Tick, sleep, repeat until cancelled (Ctrl+C), which ends the loop quietly."""
        log.info("Bot en marcha")
        try:
            while True:
                await self._sleep(await self.tick())
        except asyncio.CancelledError:
            log.info("Bot detenido")

    async def tick(self) -> float:
        """One tick with recovery; returns the seconds to sleep before the next one."""
        try:
            await self._attempt()
        except FATAL_ERRORS:
            raise
        except SESSION_ERRORS as error:  # no traceback: a request body may carry the token
            log.warning("Tick fallido (%s): %s", type(error).__name__, _short(error))
            return DEFAULT_SLEEP_SECONDS
        except Exception:  # a failing tick must never stop the bot
            log.exception("Tick fallido; sigo en el proximo")
            return DEFAULT_SLEEP_SECONDS
        return next_sleep(self._queue_ends())

    async def _attempt(self) -> None:
        try:
            await self._tick_once()
        except SESSION_ERRORS as error:
            log.warning("Sesion o token perdido (%s); reconecto y reintento", type(error).__name__)
            await self._session.ensure_session()
            await self._tick_once()

    async def _tick_once(self) -> None:
        result = await self._runner.advance(self._clock())
        for order in result.standing:
            log.info(
                "Naves en cola: %s x%d en planeta %d", order.item, order.amount, order.planet_id
            )
        for job in result.jobs:
            log.info("Orden: %s %d en planeta %d", job.item, job.level_or_amount, job.planet_id)
        for sent in await self._expeditions.advance():
            log.info("Expedicion enviada a %s con %s", sent.target, dict(sent.plan.ships))

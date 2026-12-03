"""The bot loop: each tick advances the account's paths and standing orders, then sends
expeditions, and sleeps until the next useful moment.

Pure orchestration: the runner, the expedition dispatcher, the session, the clock and the sleep
are injected, so it runs without a browser.
"""

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable, Iterable, Sequence
from dataclasses import dataclass
from typing import Protocol

from ogame_bot.defense.model import DefenseTick
from ogame_bot.domain.account import Account
from ogame_bot.domain.expeditions import SentExpedition
from ogame_bot.domain.path_runner import TickResult
from ogame_bot.domain.session_errors import SESSION_ERRORS, short_message
from ogame_bot.gameforge import AccountNotFoundError, NotAuthenticatedError, WrongUniverseError

log = logging.getLogger(__name__)

DEFAULT_SLEEP_SECONDS = 60.0
MIN_SLEEP_SECONDS = 5.0
RECOVERY_BACKOFF_SECONDS = (60.0, 120.0, 300.0, 600.0)
"""Waits after consecutive failed recoveries; the last one repeats."""
TICK_TIMEOUT_SECONDS = 180.0
"""Upper bound for one tick attempt; a hung page must not freeze the loop forever."""
FATAL_ERRORS = (NotAuthenticatedError, WrongUniverseError, AccountNotFoundError)
"""Auth and account problems a retry cannot fix: the bot stops and `__main__` exits 1."""


def next_sleep(finishes_in: Iterable[float]) -> float:
    """Seconds to sleep: the soonest queue end, at most `DEFAULT_SLEEP_SECONDS`, raised to
    `MIN_SLEEP_SECONDS`. Nothing queued sleeps `DEFAULT_SLEEP_SECONDS`."""
    wait = min((*finishes_in, DEFAULT_SLEEP_SECONDS))
    return max(MIN_SLEEP_SECONDS, wait)


def queue_ends(account: Account) -> list[float]:
    """Seconds until each running job of the account finishes, as of the last refresh."""
    return [job.finishes_in for planet in account.planets.values() for job in planet.queued_jobs()]


@dataclass(frozen=True)
class TickReport:
    """How one tick ended, for whoever watches the bot. `result` is None when the tick failed,
    and `error` is then a short "Type: message" with no traceback."""

    at: float
    duration: float
    result: TickResult | None
    plan_line: str | None
    error: str | None
    failed_recoveries: int


class TickPublisher(Protocol):
    """Receives a report after every tick, synchronously; it must not raise or block."""

    def publish(self, report: TickReport) -> None:
        """Take note of a finished tick."""
        ...


class RecoveryFailedError(Exception):
    """`ensure_session` failed (lobby or game not loading); the cause is chained."""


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

    async def ensure_session(self, verify: bool = False) -> object:
        """Log in again if the session dropped; `verify` reloads the tab instead of trusting it."""
        ...


class TickMetrics(Protocol):
    """`MetricsRecorder`: measures each tick; it never raises."""

    async def after_tick(
        self, now: float, result: TickResult, sent: Sequence[SentExpedition]
    ) -> None:
        """Record a finished tick."""
        ...

    def close(self, now: float) -> None:
        """Clean shutdown."""
        ...


class PlanStatus(Protocol):
    """`PlanReporter`: the plan line of a tick, or None when it repeats the last one."""

    def line(self, now: float, result: TickResult) -> str | None:
        """The line to log for this tick."""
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
        metrics: TickMetrics | None = None,
        plan_status: PlanStatus | None = None,
        publisher: TickPublisher | None = None,
        defense: DefenseTick | None = None,
    ) -> None:
        self._runner = runner
        self._expeditions = expeditions
        self._session = session
        self._queue_ends = queue_ends
        self._clock = clock
        self._sleep = sleep
        self._metrics = metrics
        self._plan_status = plan_status
        self._publisher = publisher
        self._defense = defense
        self._defense_errors: set[type[Exception]] = set()
        self._failed_recoveries = 0
        self._recover_first = False
        self._last_plan_line: str | None = None

    async def run(self) -> None:
        """Tick, sleep, repeat until cancelled (Ctrl+C), which ends the loop quietly."""
        log.info("Bot en marcha")
        try:
            while True:
                await self._sleep(await self.tick())
        except asyncio.CancelledError:
            log.info("Bot detenido")
        finally:
            if self._metrics is not None:
                self._metrics.close(self._clock())

    async def tick(self) -> float:
        """One tick with recovery; returns the seconds to sleep before the next one."""
        started = self._clock()
        defense_wake = await self._check_defense(started)
        try:
            result = await asyncio.wait_for(self._attempt(), TICK_TIMEOUT_SECONDS)
        except FATAL_ERRORS:
            raise
        except Exception as error:  # a failing tick must never stop the bot
            return self._failure_wait(started, error)
        self._failed_recoveries = 0
        self._publish(started, result, None)
        wakes = [*self._queue_ends(), *([] if defense_wake is None else [defense_wake])]
        return next_sleep(wakes)

    def _failure_wait(self, started: float, error: Exception) -> float:
        """Log and publish a failed tick; returns the seconds to sleep before the next one."""
        if isinstance(error, TimeoutError):  # our own bound; a Ctrl+C is a CancelledError
            message = f"TimeoutError: sin respuesta en {TICK_TIMEOUT_SECONDS:.0f} s"
            log.warning(
                "Tick fallido (TimeoutError): sin respuesta en %.0f s", TICK_TIMEOUT_SECONDS
            )
            self._recover_first = True
        elif isinstance(error, SESSION_ERRORS):  # no traceback: a request body may carry the token
            message = f"{type(error).__name__}: {short_message(error)}"
            log.warning("Tick fallido (%s): %s", type(error).__name__, short_message(error))
        elif isinstance(error, RecoveryFailedError):
            cause = error.__cause__ or error
            message = f"{type(cause).__name__}: {short_message(cause)}"
            log.warning("Recuperacion fallida (%s): %s", type(cause).__name__, short_message(cause))
        else:
            log.exception("Tick fallido; sigo en el proximo")
            self._publish(started, None, type(error).__name__)
            return DEFAULT_SLEEP_SECONDS
        wait = self._recovery_wait()
        self._publish(started, None, message)
        return wait

    async def _check_defense(self, now: float) -> float | None:
        """Seconds until the defense wants another look; a failure is logged once per type and
        never stops the tick."""
        if self._defense is None:
            return None
        try:
            outcome = await self._defense.check(now)
        except Exception as error:  # the defense must never stop the runner or the expeditions
            if type(error) not in self._defense_errors:
                self._defense_errors.add(type(error))
                log.exception("Defensa fallida; sigo con el tick")
            return None
        self._defense_errors.clear()
        return outcome.wake_in

    def _publish(self, started: float, result: TickResult | None, error: str | None) -> None:
        if self._publisher is None:
            return
        now = self._clock()
        report = TickReport(
            now, now - started, result, self._last_plan_line, error, self._failed_recoveries
        )
        try:
            self._publisher.publish(report)
        except Exception:  # the debug view is a courtesy: it must never break a tick
            log.exception("No pude publicar el estado del tick")

    def _recovery_wait(self) -> float:
        """Seconds to wait after a failed recovery: grows with consecutive failures."""
        steps = RECOVERY_BACKOFF_SECONDS
        wait = steps[min(self._failed_recoveries, len(steps) - 1)]
        self._failed_recoveries += 1
        return wait

    async def _attempt(self) -> TickResult:
        if self._recover_first:  # the last tick hung: the page may be dead, so reconnect first
            await self._recover()
            self._recover_first = False
        try:
            return await self._tick_once()
        except SESSION_ERRORS as error:
            log.warning("Sesion o token perdido (%s); reconecto y reintento", type(error).__name__)
            await self._recover()
            return await self._tick_once()

    async def _recover(self) -> None:
        try:
            await self._session.ensure_session(verify=True)
        except FATAL_ERRORS:
            raise
        except Exception as error:
            raise RecoveryFailedError(type(error).__name__) from error

    async def _tick_once(self) -> TickResult:
        result = await self._runner.advance(self._clock())
        for order in result.standing:
            log.info(
                "Naves en cola: %s x%d en planeta %d", order.item, order.amount, order.planet_id
            )
        for job in result.jobs:
            log.info("Orden: %s %d en planeta %d", job.item, job.level_or_amount, job.planet_id)
        sent_expeditions = await self._expeditions.advance()
        for sent in sent_expeditions:
            log.info("Expedicion enviada a %s con %s", sent.target, dict(sent.plan.ships))
        if self._metrics is not None:
            await self._metrics.after_tick(self._clock(), result, sent_expeditions)
        self._log_plan(result)
        return result

    def _log_plan(self, result: TickResult) -> None:
        if self._plan_status is None:
            return
        try:
            line = self._plan_status.line(self._clock(), result)
        except Exception:  # the status is a courtesy: it must never break a tick
            log.exception("No pude armar el estado del plan")
            return
        if line is not None:
            self._last_plan_line = line
            log.info("%s", line)

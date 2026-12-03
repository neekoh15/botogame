"""The metrics recorder the bot loop calls after each tick.

It writes the raw tick and expedition lines, keeps the daily totals and reads the expedition
reports. Clock, writers, report source and cost model are injected. Nothing here may break a
tick: every step is guarded, a failure is logged and the next step still runs.
"""

import logging
from collections.abc import Callable, Mapping, Sequence
from typing import Any, Protocol

from ogame_bot.domain.expeditions import SentExpedition
from ogame_bot.domain.path_runner import TickResult
from ogame_bot.domain.session_errors import SESSION_ERRORS, short_message
from ogame_bot.game.errors import GameError
from ogame_bot.game.messages import ParsedMessages
from ogame_bot.metrics.days import DailyAccumulator
from ogame_bot.metrics.ledger import ExpeditionLedger, ExpeditionRecord, LedgerState, SentRecord
from ogame_bot.metrics.spend import tick_spend
from ogame_bot.planner.specs import GameRules
from ogame_bot.planner.states import Amounts

log = logging.getLogger(__name__)

DEFAULT_POLL_SECONDS = 300.0
"""Least time between two reads of the expedition messages."""


class ReportSource(Protocol):
    """Reads the expedition reports from the game."""

    async def fetch(self) -> ParsedMessages:
        """The reports on the first page of the expedition messages."""
        ...


class RecordWriter(Protocol):
    """Appends one JSON line."""

    def write(self, record: Mapping[str, Any]) -> None:
        """Append `record`."""
        ...


class StateStore(Protocol):
    """Persists the ledger state."""

    def save(self, state: LedgerState) -> None:
        """Replace the saved state."""
        ...


class MetricsRecorder:
    """Measures queue use, spend and expedition results as the loop runs."""

    def __init__(
        self,
        *,
        rules: GameRules,
        cargo_of: Callable[[int], int],
        reports: ReportSource,
        ticks: RecordWriter,
        expeditions: RecordWriter,
        ledger: ExpeditionLedger,
        store: StateStore,
        daily: DailyAccumulator,
        poll_seconds: float = DEFAULT_POLL_SECONDS,
    ) -> None:
        self._rules = rules
        self._cargo_of = cargo_of
        self._reports = reports
        self._ticks = ticks
        self._expeditions = expeditions
        self._ledger = ledger
        self._store = store
        self._daily = daily
        self._poll_seconds = poll_seconds
        self._last_poll: float | None = None
        self._read_once = False  # a fetch has succeeded since start

    async def after_tick(
        self, now: float, result: TickResult, sent: Sequence[SentExpedition]
    ) -> None:
        """Record one finished tick. Never raises (except cancellation)."""
        self._guard_sync("tiempo de colas", lambda: self._daily.advance(now, result.queues))
        await self._guard("lectura de expediciones", self._poll(now))
        self._guard_sync("expediciones enviadas", lambda: self._note_sent(now, sent))
        self._guard_sync("registro del tick", lambda: self._log_tick(now, result, len(sent)))

    def close(self, now: float) -> None:
        """Clean shutdown: write the partial day. Never raises."""
        self._guard_sync("reporte diario", lambda: self._daily.close(now))

    async def _poll(self, now: float) -> None:
        if not self._poll_due(now):
            return
        self._last_poll = now
        first_read = not self._read_once
        parsed = await self._reports.fetch()
        self._read_once = True
        if parsed.skipped:
            log.warning("%d mensajes de expedicion sin id; los salto", parsed.skipped)
        if first_read and self._ledger.is_empty:  # old history is not a returning expedition
            self._ledger.baseline(parsed.reports)
            self._store.save(self._ledger.state)
            return
        records = self._ledger.record(parsed.reports, now)
        for record in records:
            self._record_expedition(record)
        if records:
            self._store.save(self._ledger.state)

    def _poll_due(self, now: float) -> bool:
        """The first read always; then only while a sent expedition waits, and not too often."""
        if self._last_poll is None:
            return True
        waiting = self._ledger.has_pending or (not self._read_once and self._ledger.is_empty)
        return waiting and now - self._last_poll >= self._poll_seconds

    def _record_expedition(self, record: ExpeditionRecord) -> None:
        self._expeditions.write(record.to_dict())
        self._daily.totals.add_expedition(record)
        log.info(
            "Expedicion %s: %s, recursos %d, llenado %s",
            record.report.report_id,
            record.report.outcome.value,
            record.report.resources_found,
            "?" if record.fill is None else f"{record.fill:.0%}",
        )

    def _note_sent(self, now: float, sent: Sequence[SentExpedition]) -> None:
        for expedition in sent:
            ships = {str(ship): count for ship, count in expedition.plan.ships.items()}
            capacity = sum(
                self._cargo_of(ship) * count for ship, count in expedition.plan.ships.items()
            )
            self._ledger.note_sent(SentRecord(now, ships, capacity))
        self._daily.totals.sent += len(sent)
        if sent:
            self._store.save(self._ledger.state)

    def _log_tick(self, now: float, result: TickResult, sent: int) -> None:
        spend = tick_spend(result, self._rules)
        for category, amounts in spend.items():
            self._daily.totals.add_spend(category, amounts)
        self._ticks.write(
            {
                "ts": now,
                "queues": [
                    {"planet": q.planet_id, "queue": q.queue.value, "state": q.state.value}
                    for q in result.queues
                ],
                "spend": {c: _amounts_dict(a) for c, a in spend.items()},
                "expeditions_sent": sent,
            }
        )

    async def _guard(self, what: str, step: Any) -> None:
        try:
            await step
        except SESSION_ERRORS as error:  # no traceback: a request body may carry the token
            log.warning("Metricas (%s): %s: %s", what, type(error).__name__, short_message(error))
        except GameError as error:
            log.warning("Metricas (%s): %s", what, error)
        except Exception:  # measuring must never break a tick
            log.exception("Metricas (%s) fallo", what)

    def _guard_sync(self, what: str, step: Callable[[], object]) -> None:
        try:
            step()
        except Exception:  # measuring must never break a tick
            log.exception("Metricas (%s) fallo", what)


def _amounts_dict(amounts: Amounts) -> dict[str, int]:
    return {
        "metal": round(amounts.metal),
        "crystal": round(amounts.crystal),
        "deuterium": round(amounts.deuterium),
    }

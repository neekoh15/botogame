"""Daily totals: queue time per state, spend, expeditions. Pure; a writer is injected.

Time between two ticks is attributed to the queue states seen at the earlier tick (a queue stays
as the tick left it until the next one). Days are local calendar days; an interval that crosses
midnight is split. A gap longer than `MAX_GAP_SECONDS` (the PC slept, the bot was down) is not
attributed to any state.
"""

import logging
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from typing import Any, Protocol

from ogame_bot.domain.queue_status import QueueState, QueueStatus
from ogame_bot.metrics.ledger import ExpeditionRecord
from ogame_bot.planner.states import Amounts

log = logging.getLogger(__name__)

MAX_GAP_SECONDS = 900.0
RESOURCE_NAMES = ("metal", "crystal", "deuterium")


class DailyWriter(Protocol):
    """Where a finished (or partial) day goes."""

    def write(self, day: date, report: Mapping[str, Any], *, partial: bool) -> None:
        """Persist `report` for `day`."""
        ...


def local_day(timestamp: float) -> date:
    """The local calendar day of a timestamp."""
    return datetime.fromtimestamp(timestamp).date()


def day_end(day: date) -> float:
    """Timestamp of the local midnight that closes `day`."""
    return datetime.combine(day + timedelta(days=1), time.min).timestamp()


def _pct(part: float, whole: float) -> float:
    return round(100.0 * part / whole, 1) if whole > 0 else 0.0


@dataclass
class DayTotals:
    """Everything measured on one local day."""

    day: date
    queue_seconds: dict[str, Counter[QueueState]] = field(
        default_factory=lambda: defaultdict(Counter)
    )
    spend: dict[str, Amounts] = field(default_factory=dict)
    sent: int = 0
    outcomes: Counter[str] = field(default_factory=Counter)
    found: Counter[str] = field(default_factory=Counter)
    fills: list[float] = field(default_factory=list)
    full_cargoes: int = 0

    def add_interval(self, seconds: float, statuses: Iterable[QueueStatus]) -> None:
        """Attribute `seconds` to the state of every queue (summed per queue kind)."""
        for status in statuses:
            self.queue_seconds[status.queue.value][status.state] += seconds

    def add_spend(self, category: str, amounts: Amounts) -> None:
        self.spend[category] = self.spend.get(category, Amounts()) + amounts

    def add_expedition(self, record: ExpeditionRecord) -> None:
        report = record.report
        self.outcomes[report.outcome.value] += 1
        for name in RESOURCE_NAMES:
            self.found[name] += getattr(report, name)
        self.found["dark_matter"] += report.dark_matter
        if record.fill is not None:
            self.fills.append(record.fill)
        self.full_cargoes += bool(record.cargo_full)

    def report(self) -> dict[str, Any]:
        """The JSON summary of the day."""
        return {
            "day": self.day.isoformat(),
            "queues": {
                queue: self._queue_report(seconds)
                for queue, seconds in sorted(self.queue_seconds.items())
            },
            "spend": {
                category: {name: round(getattr(a, name)) for name in RESOURCE_NAMES}
                for category, a in sorted(self.spend.items())
            },
            "expeditions": {
                "sent": self.sent,
                "returned": sum(self.outcomes.values()),
                "outcomes": dict(self.outcomes),
                "found": dict(self.found),
                "avg_fill_pct": _pct(sum(self.fills), len(self.fills)) if self.fills else None,
                "full_cargoes": self.full_cargoes,
            },
            "income_from_mines": None,  # the game reads expose no production yet
        }

    @staticmethod
    def _queue_report(seconds: Mapping[QueueState, float]) -> dict[str, float]:
        total = sum(seconds.values())
        return {
            "observed_seconds": round(total),
            **{f"{state.value}_pct": _pct(seconds.get(state, 0.0), total) for state in QueueState},
        }

    def summary_line(self) -> str:
        """One Spanish log line with the headline numbers."""
        report = self.report()
        queues = " ".join(
            f"{queue}={data[f'{QueueState.BUSY.value}_pct']}%"
            for queue, data in report["queues"].items()
        )
        expeditions = report["expeditions"]
        return (
            f"Resumen {report['day']}: colas ocupadas {queues or 'sin datos'}; "
            f"expediciones {expeditions['returned']} (enviadas {expeditions['sent']}) "
            f"{expeditions['outcomes']}; recursos {expeditions['found']}; "
            f"llenado medio {expeditions['avg_fill_pct']}%; gasto {report['spend']}"
        )


class DailyAccumulator:
    """Keeps the totals of the current local day and writes a day when it rolls over."""

    def __init__(self, writer: DailyWriter, start: float) -> None:
        self._writer = writer
        self._last = start
        self._statuses: tuple[QueueStatus, ...] = ()
        self.totals = DayTotals(local_day(start))

    def advance(self, now: float, statuses: Iterable[QueueStatus]) -> None:
        """Attribute the time since the last call to the previous states, roll the day over if
        `now` is past local midnight, and remember `statuses` for the next interval."""
        gap = now - self._last
        if 0 < gap <= MAX_GAP_SECONDS:
            self._attribute(now)
        elif local_day(now) != self.totals.day:
            self._roll(local_day(now))
        self._last = now
        self._statuses = tuple(statuses)

    def _attribute(self, now: float) -> None:
        boundary = day_end(self.totals.day)
        if now < boundary:
            self.totals.add_interval(now - self._last, self._statuses)
            return
        self.totals.add_interval(boundary - self._last, self._statuses)
        self._roll(local_day(now))
        self.totals.add_interval(now - boundary, self._statuses)

    def _roll(self, new_day: date) -> None:
        try:
            self._writer.write(self.totals.day, self.totals.report(), partial=False)
        except OSError:
            log.exception("No pude escribir el reporte del dia %s", self.totals.day)
        self._log(self.totals)
        self.totals = DayTotals(new_day)

    def close(self, now: float) -> None:
        """Clean shutdown: count the time up to `now` and write the day as partial."""
        self.advance(now, ())
        self._writer.write(self.totals.day, self.totals.report(), partial=True)
        self._log(self.totals)

    @staticmethod
    def _log(totals: DayTotals) -> None:
        log.info(totals.summary_line())

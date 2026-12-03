"""Expedition ledger: matches the reports that come back with what was sent, once each.

Pure. The game's report does not say which fleet it belongs to, so reports are paired with the
sent expeditions in order (the oldest unmatched send first; every expedition holds and flies
the same time). A report whose send is unknown (state lost, older than the bot) has no capacity.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from ogame_bot.game.messages import ExpeditionOutcome, ExpeditionReport

FULL_FILL = 0.99
"""A resource find that fills at least this share of the cargo counts as a full cargo."""
MAX_SEEN = 1000
MAX_PENDING = 50


@dataclass(frozen=True)
class SentRecord:
    """An expedition the game accepted: ship counts by ship id and their total cargo capacity."""

    sent_at: float
    ships: Mapping[str, int]
    capacity: int


@dataclass(frozen=True)
class ExpeditionRecord:
    """A report matched to what was sent. `fill` and `cargo_full` only exist for resource finds
    whose sent capacity is known."""

    report: ExpeditionReport
    recorded_at: float
    sent: SentRecord | None
    fill: float | None
    cargo_full: bool | None

    def to_dict(self) -> dict[str, Any]:
        """The JSON line of this expedition."""
        report = self.report
        return {
            "report_id": report.report_id,
            "reported_at": report.reported_at,
            "recorded_at": self.recorded_at,
            "outcome": report.outcome.value,
            "metal": report.metal,
            "crystal": report.crystal,
            "deuterium": report.deuterium,
            "dark_matter": report.dark_matter,
            "sent_ships": dict(self.sent.ships) if self.sent else None,
            "capacity": self.sent.capacity if self.sent else None,
            "fill": self.fill,
            "cargo_full": self.cargo_full,
        }


@dataclass
class LedgerState:
    """What survives a restart: the report ids already recorded and the sends not yet matched."""

    seen: list[str] = field(default_factory=list)
    pending: list[SentRecord] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "seen": self.seen,
            "pending": [
                {"sent_at": p.sent_at, "ships": dict(p.ships), "capacity": p.capacity}
                for p in self.pending
            ],
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "LedgerState":
        """Rebuild from `to_dict`; ValueError/KeyError/TypeError when the shape is wrong."""
        pending = [
            SentRecord(float(p["sent_at"]), dict(p["ships"]), int(p["capacity"]))
            for p in data.get("pending", [])
        ]
        return cls([str(i) for i in data.get("seen", [])], pending)


def _order_key(report: ExpeditionReport) -> tuple[int, str]:
    return (len(report.report_id), report.report_id)  # numeric ids compare by value


def _fill_of(report: ExpeditionReport, sent: SentRecord | None) -> float | None:
    if report.outcome is not ExpeditionOutcome.RESOURCES or sent is None or sent.capacity <= 0:
        return None
    return report.resources_found / sent.capacity


class ExpeditionLedger:
    """Remembers sends and recorded report ids."""

    def __init__(self, state: LedgerState | None = None) -> None:
        self._state = state or LedgerState()
        self._seen = set(self._state.seen)

    @property
    def state(self) -> LedgerState:
        return self._state

    @property
    def has_pending(self) -> bool:
        """True while some sent expedition has no report yet."""
        return bool(self._state.pending)

    def note_sent(self, sent: SentRecord) -> None:
        """Remember an accepted send until its report arrives."""
        self._state.pending.append(sent)
        del self._state.pending[:-MAX_PENDING]

    @property
    def is_empty(self) -> bool:
        """True with nothing seen and nothing pending: a first run, or a lost state file."""
        return not self._state.seen and not self._state.pending

    def baseline(self, reports: Iterable[ExpeditionReport]) -> None:
        """Mark `reports` as seen without recording them (history from before the bot)."""
        for report in reports:
            if report.report_id not in self._seen:
                self._seen.add(report.report_id)
                self._state.seen.append(report.report_id)
        del self._state.seen[:-MAX_SEEN]

    def record(self, reports: Iterable[ExpeditionReport], now: float) -> list[ExpeditionRecord]:
        """The reports not seen before, oldest first, each paired with its send; they are
        marked seen, so a later call (or a restart with the saved state) skips them."""
        records: list[ExpeditionRecord] = []
        for report in sorted(reports, key=_order_key):
            if report.report_id in self._seen:
                continue
            sent = self._state.pending.pop(0) if self._state.pending else None
            fill = _fill_of(report, sent)
            full = None if fill is None else fill >= FULL_FILL
            records.append(ExpeditionRecord(report, now, sent, fill, full))
            self._seen.add(report.report_id)
            self._state.seen.append(report.report_id)
        del self._state.seen[:-MAX_SEEN]
        return records

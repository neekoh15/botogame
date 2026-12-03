"""The plan line: one segment per queue and a change detector that decides when to log it.

Pure: text and decisions only. User-facing wording is Spanish.
"""

import time
from dataclasses import dataclass

from ogame_bot.planner.contracts import Amounts

HEARTBEAT_SECONDS = 15 * 60.0
"""An unchanged plan is logged again after this long."""
CALCULATING = "calculando"
SEPARATOR = " | "
_RESOURCES = (("metal", "metal"), ("cristal", "crystal"), ("deuterio", "deuterium"))
"""Spanish name and `Amounts` field of each resource."""
_MINUTE = 60.0
_HOUR = 3600.0


@dataclass(frozen=True)
class QueueEntry:
    """One queue of the plan; `item` reads like "Espionaje 4". It is busy when `finishes_at` is
    set, waiting for resources when `missing` is set, and otherwise `text` says what it does or
    why it does nothing.

    `rate` is the paying planet's income per second (None until it is estimated). `reason` is why
    an auto step exists ("" for a path step); it is shown next to the item.
    """

    label: str
    item: str = ""
    finishes_at: float | None = None
    missing: Amounts | None = None
    rate: Amounts | None = None
    text: str = ""
    reason: str = ""

    def key(self) -> tuple[object, ...]:
        """What identifies this entry's state; time and ETA left out so they never count as a
        change. A missing resource that gets covered does."""
        short = tuple(name for name, _ in _short(self.missing))
        return (self.label, self.item, self.finishes_at is not None, short, self.text, self.reason)


def _short(missing: Amounts | None) -> list[tuple[str, float]]:
    if missing is None:
        return []
    shortfalls = [(name, getattr(missing, field)) for name, field in _RESOURCES]
    return [(name, amount) for name, amount in shortfalls if amount > 0.5]


def _number(value: float) -> str:
    return f"{value:,.0f}".replace(",", ".")


def _duration(seconds: float) -> str:
    if seconds < 90 * _MINUTE:
        return f"~{max(1, round(seconds / _MINUTE))} min"
    hours, rest = divmod(round(seconds / _MINUTE), 60)
    return f"~{hours} h {rest} min" if rest else f"~{hours} h"


def _eta(missing: Amounts, rate: Amounts | None) -> str:
    if rate is None:
        return CALCULATING
    seconds = 0.0
    for name, field in _RESOURCES:
        short = getattr(missing, field)
        if short <= 0.5:
            continue
        income = getattr(rate, field)
        if income <= 0:
            return f"sin ingresos de {name}"
        seconds = max(seconds, short / income)
    return _duration(seconds)


def _clock(epoch: float) -> str:
    return time.strftime("%H:%M", time.localtime(epoch))


def format_entry(entry: QueueEntry) -> str:
    """`Label -> ...`: running (item, level, end time), waiting (missing amounts, ETA) or text."""
    why = f"{entry.reason}; " if entry.reason else ""
    if entry.finishes_at is not None:
        return f"{entry.label} -> {entry.item} ({why}en curso, termina {_clock(entry.finishes_at)})"
    if entry.missing is not None:
        short = ", ".join(f"{_number(amount)} {name}" for name, amount in _short(entry.missing))
        eta = _eta(entry.missing, entry.rate)
        return f"{entry.label} -> {entry.item} ({why}faltan {short}, {eta})"
    return f"{entry.label} -> {entry.text}"


def format_plan(entries: list[QueueEntry]) -> str:
    """The whole line: `Plan: <entry> | <entry> | ...`."""
    return "Plan: " + SEPARATOR.join(format_entry(entry) for entry in entries)


class PlanLogGate:
    """Says when the plan is worth logging: the first time, when its state changes, and once per
    `HEARTBEAT_SECONDS` while it stays the same."""

    def __init__(self, heartbeat: float = HEARTBEAT_SECONDS) -> None:
        self._heartbeat = heartbeat
        self._last_key: tuple[tuple[object, ...], ...] | None = None
        self._last_at = 0.0

    def should_log(self, entries: list[QueueEntry], now: float) -> bool:
        """True (and remembered) when `entries` differ from the last logged plan or the
        heartbeat is due."""
        key = tuple(entry.key() for entry in entries)
        due = self._last_key is None or key != self._last_key
        due = due or now - self._last_at >= self._heartbeat
        if due:
            self._last_key = key
            self._last_at = now
        return due

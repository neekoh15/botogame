"""Detect-only defense: notices incoming hostile fleets, logs and journals them, and says when to
look again. It holds no fleet port, so it cannot send, recall or check a target."""

import logging
from collections.abc import Callable, Iterable
from typing import Protocol

from ogame_bot.defense.config import DefenseConfig, DefenseMode
from ogame_bot.defense.format import new_threat_line
from ogame_bot.defense.model import DefenseOutcome, EventSource, Threat
from ogame_bot.defense.threats import find_threats, own_landings
from ogame_bot.defense.wake import wake_in
from ogame_bot.game.contracts import Coords, EventCounts
from ogame_bot.game.events import sanitize_event_html

log = logging.getLogger(__name__)

DUMP_INTERVAL_S = 1800.0
"""Minimum local seconds between two saved event-list dumps."""
_IDLE = DefenseOutcome(None, ())


class WatchSource(EventSource, Protocol):
    """What the watch reads: the cheap box counts, the full list and its raw HTML."""

    async def counts(self) -> EventCounts:
        """Hostile, neutral and friendly counts (one cheap call)."""
        ...

    async def event_html(self) -> str:
        """Raw event list HTML, only for the debug dump."""
        ...


class ThreatJournal(Protocol):
    """`AlertJournal`: records threats that appear and disappear."""

    def threat_new(self, threat: Threat, now: float) -> None:
        """A threat showed up."""
        ...

    def threat_gone(self, threat: Threat, now: float) -> None:
        """A threat disappeared (last known state)."""
        ...


class ThreatWatch:
    """`DefenseTick` for the `detect` stage (`act` is not implemented and behaves as detect)."""

    def __init__(
        self,
        source: WatchSource,
        homes: Callable[[], Iterable[Coords]],
        config: DefenseConfig,
        journal: ThreatJournal,
        save_dump: Callable[[str], None],
    ) -> None:
        self._source = source
        self._homes = homes
        self._config = config
        self._journal = journal
        self._save_dump = save_dump
        self._known: dict[int, Threat] = {}
        self._unparsed_reported = False
        self._act_warned = False
        self._last_dump: float | None = None

    @property
    def threats(self) -> tuple[Threat, ...]:
        """The threats seen at the last check."""
        return tuple(self._known.values())

    async def check(self, now: float) -> DefenseOutcome:
        """One read: counts first, the full list only when something hostile is around."""
        if self._config.mode is DefenseMode.OFF:
            return _IDLE
        self._warn_act_unsupported()
        counts = await self._source.counts()
        if counts.hostile == 0 and not self._known:
            self._unparsed_reported = False
            return _IDLE
        snapshot = await self._source.snapshot()
        homes = list(self._homes())
        threats = find_threats(snapshot, homes)
        if counts.hostile > 0 and not threats:
            await self._report_unparsed(now)
        else:
            self._unparsed_reported = False
        self._announce(threats, now)
        landings = own_landings(snapshot, homes)
        return DefenseOutcome(wake_in(threats, landings, snapshot, self._config), threats)

    def _warn_act_unsupported(self) -> None:
        if self._config.mode is DefenseMode.ACT and not self._act_warned:
            self._act_warned = True
            log.error("Defensa: modo act no implementado; sigo en detect")

    def _announce(self, threats: tuple[Threat, ...], now: float) -> None:
        current = {t.fleet_id: t for t in threats}
        for fleet_id, threat in current.items():
            if fleet_id not in self._known:
                log.warning("%s", new_threat_line(threat))
                self._journal.threat_new(threat, now)
        for fleet_id, threat in self._known.items():
            if fleet_id not in current:
                log.info("Amenaza %d desaparecio (recall o impacto)", fleet_id)
                self._journal.threat_gone(threat, now)
        self._known = current

    async def _report_unparsed(self, now: float) -> None:
        """Hostile fleets are counted but none was parsed: say it once per episode, and save a
        sanitized copy of the list at most every `DUMP_INTERVAL_S`."""
        if not self._unparsed_reported:
            self._unparsed_reported = True
            log.error("Hay flotas hostiles segun el contador pero no pude leer ninguna amenaza")
        if self._last_dump is not None and now - self._last_dump < DUMP_INTERVAL_S:
            return
        self._last_dump = now
        try:
            self._save_dump(sanitize_event_html(await self._source.event_html()))
        except Exception:  # the dump is a courtesy: it must never break the watch
            log.exception("No pude guardar el volcado de eventos")

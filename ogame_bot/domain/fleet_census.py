"""The whole fleet per ship type: docked on each planet, in flight, and the total of both."""

import logging
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol

from ogame_bot.domain.account import Account
from ogame_bot.game.errors import GameError
from ogame_bot.game.fleet_movements import FleetMovement
from ogame_bot.game.models import FleetStatus

logger = logging.getLogger(__name__)

NameOf = Callable[[str], str]


@dataclass(frozen=True)
class FleetCensus:
    """Ships by catalog key. `in_flight` is None when the movement page could not be read: the
    total then holds only what is docked, so callers needing the real total must check it."""

    docked: Mapping[int, Mapping[str, int]]
    """Per planet id, the docked ships (types with a count above 0)."""
    in_flight: Mapping[str, int] | None

    @property
    def planet(self) -> Mapping[str, int]:
        """Docked ships summed over every planet."""
        summed: Counter[str] = Counter()
        for ships in self.docked.values():
            summed.update(ships)
        return dict(summed)

    @property
    def in_flight_known(self) -> bool:
        return self.in_flight is not None

    def total(self, key: str) -> int:
        """Docked plus in flight of one ship type (docked only when in flight is unknown)."""
        return self.planet.get(key, 0) + (self.in_flight or {}).get(key, 0)

    def keys(self) -> list[str]:
        """Every ship type seen, docked or in flight, by total (largest first) then key."""
        seen = set(self.planet) | set(self.in_flight or {})
        return sorted(seen, key=lambda key: (-self.total(key), key))


def census_of(account: Account, movements: Sequence[FleetMovement] | None) -> FleetCensus:
    """The census of the account's docked ships and the fleets in `movements` (None: unknown)."""
    docked = {
        planet.id: {k: s.amount for k, s in planet.ships.items() if s.amount > 0}
        for planet in account.planets.values()
    }
    if movements is None:
        return FleetCensus(docked, None)
    flying: Counter[str] = Counter()
    for fleet in movements:
        flying.update(fleet.ships)
    return FleetCensus(docked, dict(flying))


def census_line(census: FleetCensus, name_of: NameOf) -> str:
    """One Spanish line, `Flota (total/planeta/vuelo): <nombre> t/p/v, ...`, for the types owned."""
    planet = census.planet
    parts = []
    for key in census.keys():
        flying = census.in_flight.get(key, 0) if census.in_flight is not None else "?"
        parts.append(f"{name_of(key)} {census.total(key)}/{planet.get(key, 0)}/{flying}")
    return "Flota (total/planeta/vuelo): " + ", ".join(parts)


class MovementSource(Protocol):
    """Reads the own fleets in flight; `domain.live_fleet.LiveMovements` satisfies it."""

    async def fleet_movements(self) -> tuple[FleetMovement, ...]:
        """The fleets in flight; raises `GameError` when the page cannot be read."""
        ...


class CensusReader:
    """Reads the census once per tick and logs the fleet line only when it changes."""

    def __init__(self, source: MovementSource, name_of: NameOf = lambda key: key) -> None:
        self._source = source
        self._name_of = name_of
        self._logged: str | None = None
        self.last: FleetCensus | None = None

    async def read(self, account: Account, status: FleetStatus | None) -> FleetCensus:
        """The census now; a failed movement read logs a warning and leaves in flight unknown.

        With `status` showing no fleet out, the movement page is not requested at all.
        """
        census = census_of(account, await self._movements(status))
        self.last = census
        self._log_if_changed(census)
        return census

    async def _movements(self, status: FleetStatus | None) -> tuple[FleetMovement, ...] | None:
        if status is not None and status.fleets_used == 0:
            return ()
        try:
            return await self._source.fleet_movements()
        except GameError as exc:
            logger.warning("fleet movements unreadable, census counts docked ships only: %s", exc)
            return None

    def _log_if_changed(self, census: FleetCensus) -> None:
        line = census_line(census, self._name_of)
        if line != self._logged:
            self._logged = line
            logger.info(line)

"""Pure contracts of the defense: threats, tick outcome and the injected interfaces."""

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from ogame_bot.game.contracts import Coords, EventSnapshot


class ThreatKind(StrEnum):
    """What a hostile fleet is doing to the player."""

    ATTACK = "attack"
    UNION_ATTACK = "union_attack"
    ESPIONAGE = "espionage"
    MISSILE = "missile"
    OTHER = "other"


@dataclass(frozen=True)
class Threat:
    """A hostile fleet heading to the player.

    `arrival` is server epoch s; `seconds_to_impact` = arrival - `observed_server_time` (the
    snapshot's server time, never the local clock), so a responder can recompute it from
    `arrival` with a fresh server time.
    """

    fleet_id: int
    kind: ThreatKind
    origin: Coords | None
    target: Coords | None
    arrival: int
    observed_server_time: int
    seconds_to_impact: float
    ship_count: int | None = None


@dataclass(frozen=True)
class DefenseOutcome:
    """Result of one check: seconds until the next check is needed (None = no need) and threats."""

    wake_in: float | None
    threats: Sequence[Threat] = ()


class EventSource(Protocol):
    """Reads the current event list."""

    async def snapshot(self) -> EventSnapshot:
        """Return the event list with the server time."""
        ...


class DefenseTick(Protocol):
    """One defense step, called by the loop."""

    async def check(self, now: float) -> DefenseOutcome:
        """Classify threats and say when to check again.

        `now` is the local clock, used only by the loop; it is never compared with event times.
        `wake_in` is seconds from `now`, derived from the server-relative `seconds_to_impact`.
        """
        ...

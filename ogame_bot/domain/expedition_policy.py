"""The expedition policy and the plan of one expedition."""

from collections.abc import Mapping
from dataclasses import dataclass

from ogame_bot.domain.ship_keys import CARGO_KEYS
from ogame_bot.game.contracts import TechId

PROBE = "espionageProbe"


@dataclass(frozen=True)
class ExpeditionPolicy:
    """How the bot sends expeditions. Ship groups are catalog keys."""

    position: int = 16
    speed: int = 100  # percent, as `FleetOrder.speed`
    holding_hours: int = 1
    cargo_keys: tuple[str, ...] = CARGO_KEYS
    combat_priority: tuple[str, ...] = (
        "reaper",
        "destroyer",
        "bomber",
        "interceptor",
        "battleship",
        "cruiser",
        "fighterHeavy",
        "fighterLight",
    )
    single_slot_excluded: tuple[str, ...] = (
        "recycler",
        "colonyShip",
        "solarSatellite",
        "resbuggy",
        "deathstar",
    )


@dataclass(frozen=True)
class ExpeditionPlan:
    """Ships of one expedition: ship TechId to a positive count."""

    ships: Mapping[TechId, int]

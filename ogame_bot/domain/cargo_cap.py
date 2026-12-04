"""The account-wide cargo saturation cap: the capacity owned or ordered, the target and the
progress to it."""

from dataclasses import dataclass

from ogame_bot.domain.account import Account
from ogame_bot.domain.allocation import (
    AllocationConfig,
    max_find_total,
    ship_capacity,
    ships_to_cap,
    target_capacity,
)
from ogame_bot.domain.planet import Planet
from ogame_bot.domain.ship_keys import CARGO_KEYS, EXPLORER, HYPERSPACE_TECH
from ogame_bot.game.contracts import FleetStatus
from ogame_bot.planner.contracts import PlayerClass


@dataclass(frozen=True)
class CargoPriority:
    """Cargo capacity owned or ordered, and the cap it is being built towards."""

    owned: float
    target: float
    share: float = 1.0
    """Fraction of each planet's production cargo may spend; 1 is the whole stock."""


def cargo_priority(
    config: AllocationConfig, cap: "CargoCap", has_cargo_ship: bool
) -> CargoPriority | None:
    """The progress to the cap while `cargo_first` gives cargo the stock; None otherwise."""
    if not config.cargo_first or not cap.known or not has_cargo_ship:
        return None
    if cap.owned >= cap.target:
        return None
    return CargoPriority(cap.owned, cap.target, config.cargo_share)


class CargoCap:
    """The account-wide cargo saturation cap and the capacity owned or ordered so far."""

    def __init__(self, target: float | None, owned: float, hyperspace_level: int) -> None:
        self._target = target
        self._capacity = owned
        self._hyperspace = hyperspace_level

    @classmethod
    def of(
        cls, account: Account, config: AllocationConfig, status: FleetStatus | None
    ) -> "CargoCap":
        hyperspace = account.research.get(HYPERSPACE_TECH)
        level = hyperspace.level if hyperspace is not None else 0
        owned = sum(
            ship.amount * ship_capacity(ship.spec.cargo, level)
            for planet in account.planets.values()
            for key, ship in planet.ships.items()
            if key in CARGO_KEYS
        )
        if status is None:
            return cls(None, owned, level)
        slots = min(status.expeditions_max, status.fleets_max)
        bonus = (
            account.rules.universe.explorer_expedition_bonus
            if account.player_class is PlayerClass.DISCOVERER
            else 0.0
        )
        explorers = sum(
            p.ships[EXPLORER].amount for p in account.planets.values() if EXPLORER in p.ships
        )
        find = max_find_total(config, account.rules.universe.economy_speed, bonus, explorers > 0)
        return cls(target_capacity(slots, find, config.cargo_margin), owned, level)

    @property
    def owned(self) -> float:
        return self._capacity

    @property
    def target(self) -> float:
        return self._target or 0.0

    @property
    def known(self) -> bool:
        """False when the slots could not be read, so there is no cap to build towards."""
        return self._target is not None

    def per_ship(self, planet: Planet, key: str) -> int:
        """Cargo of one ship `key`, Hyperspace Technology included."""
        return ship_capacity(planet.ships[key].spec.cargo, self._hyperspace)

    def missing(self, per_ship: int) -> int:
        """Whole ships of `per_ship` capacity that still fit under the cap."""
        if self._target is None:
            return 0
        return ships_to_cap(self._capacity, self._target, per_ship)

    def add_ordered(self, capacity: float) -> None:
        """Count cargo ordered this tick, so the next planet does not order it again."""
        self._capacity += capacity

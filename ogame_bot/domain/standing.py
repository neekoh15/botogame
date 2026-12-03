"""Standing shipyard orders: cargo ships and the pathfinders that fill the expedition slots.

They run before path dispatch each tick. The bot builds nothing else on its own (no combat
ships, no probes), by construction: only the items named here are ever ordered.
"""

import logging
from typing import Protocol

from ogame_bot.domain.account import Account
from ogame_bot.domain.items import ShipType
from ogame_bot.domain.path_runner import ExecutedOrder
from ogame_bot.domain.planet import Planet
from ogame_bot.domain.ship_keys import CARGO_KEYS, EXPLORER
from ogame_bot.game.contracts import FleetStatus
from ogame_bot.game.errors import GameActionError, GameError
from ogame_bot.planner.contracts import Amounts, QueueKind

logger = logging.getLogger(__name__)

ASTROPHYSICS = "astrophysicsTechnology"
SHIPYARD_BLOCKERS = frozenset({"shipyard", "naniteFactory"})
"""Buildings whose upgrade stops the shipyard."""
_EPSILON = 1e-6


class FleetStatusSource(Protocol):
    """Reads fleet and expedition slots; `domain.expeditions.FleetPort` satisfies it."""

    async def fleet_status(self) -> FleetStatus:
        """Slots in use and available."""
        ...


class CargoStandingOrder:
    """Per planet, once Astrophysics >= 1 and the shipyard is free: top up pathfinders to the
    expedition slots, then build as many cargo ships as the remaining stock affords.

    Slots come from `fleet`, which reads the research (home) planet: only that planet tops up
    pathfinders, from its own docked count and the in-flight expeditions. Other planets build
    cargo only.
    """

    def __init__(self, fleet: FleetStatusSource) -> None:
        self._fleet = fleet

    async def run(self, account: Account, now: float) -> tuple[ExecutedOrder, ...]:
        """Orders the game accepted this tick."""
        astro = account.research.get(ASTROPHYSICS)
        if astro is None or astro.level < 1:
            return ()
        orders: list[ExecutedOrder] = []
        explorers_ordered = 0
        for planet in account.planets.values():
            if not _shipyard_free(planet):
                continue
            stock = planet.stock
            wanted = 0
            if planet.id == account.research_planet_id:  # the planet `fleet` reads
                wanted = await self._explorer_wanted(planet, explorers_ordered)
            pathfinders = await _place(planet, EXPLORER, wanted, stock)
            if pathfinders is not None:
                orders.append(pathfinders)
                stock = stock - planet.ships[EXPLORER].cost(pathfinders.amount)
                explorers_ordered += pathfinders.amount
            cargo_key = _cargo_key(planet)
            cargo = await _place(planet, cargo_key, None, stock) if cargo_key else None
            if cargo is not None:
                orders.append(cargo)
        return tuple(orders)

    async def _explorer_wanted(self, planet: Planet, explorers_ordered: int) -> int:
        explorer = planet.ships.get(EXPLORER)
        if explorer is None or not explorer.requirements_met():
            return 0
        try:
            status = await self._fleet.fleet_status()
        except GameError as exc:
            logger.warning("standing: fleet status unreadable, no pathfinder top-up: %s", exc)
            return 0
        slots = min(status.expeditions_max, status.fleets_max)
        return slots - (explorer.amount + status.expeditions_used + explorers_ordered)


def _shipyard_free(planet: Planet) -> bool:
    return not planet.busy(QueueKind.SHIPYARD) and planet.building_item() not in SHIPYARD_BLOCKERS


def _cargo_key(planet: Planet) -> str | None:
    """The best cargo ship whose requirements are met, or None."""
    for key in CARGO_KEYS:
        ship = planet.ships.get(key)
        if ship is not None and ship.requirements_met():
            return key
    return None


def _affordable(ship: ShipType, stock: Amounts) -> int:
    unit = ship.cost(1)
    limits = [
        int((have + _EPSILON) // need)
        for have, need in (
            (stock.metal, unit.metal),
            (stock.crystal, unit.crystal),
            (stock.deuterium, unit.deuterium),
        )
        if need > 0
    ]
    return min(limits, default=0)


async def _place(
    planet: Planet, key: str, wanted: int | None, stock: Amounts
) -> ExecutedOrder | None:
    """Build min(`wanted`, affordable) of `key` (all affordable when `wanted` is None)."""
    ship = planet.ships.get(key)
    if ship is None:
        return None
    amount = _affordable(ship, stock)
    if wanted is not None:
        amount = min(wanted, amount)
    if amount < 1:
        return None
    what = f"{key} x{amount} on planet {planet.id}"
    try:
        result = await ship.build(amount)
    except GameActionError as exc:
        logger.warning("standing %s: error: %s", what, exc)
        return None
    if not result.ok:
        logger.warning("standing %s: refused: %s", what, result.message)
        return None
    logger.info("standing %s: accepted", what)
    return ExecutedOrder(planet.id, key, amount)

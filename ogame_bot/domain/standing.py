"""Standing shipyard orders: cargo ships and the pathfinders that fill the expedition slots.

They run before path dispatch each tick. The bot builds nothing else on its own (no combat
ships, no probes), by construction: only the items named here are ever ordered.
"""

import logging
from typing import Protocol

from ogame_bot.domain.account import Account
from ogame_bot.domain.allocation import (
    AllocationConfig,
    max_find_total,
    ship_capacity,
    ships_to_cap,
    surplus,
    target_capacity,
)
from ogame_bot.domain.items import ShipType
from ogame_bot.domain.path_runner import ExecutedOrder
from ogame_bot.domain.planet import Planet
from ogame_bot.domain.ship_keys import CARGO_KEYS, EXPLORER, FORBIDDEN_BUILD_KEYS, HYPERSPACE_TECH
from ogame_bot.game.contracts import FleetStatus
from ogame_bot.game.errors import GameActionError, GameError
from ogame_bot.planner.contracts import Amounts, PlayerClass, QueueKind, StepRef
from ogame_bot.planner.dispatch_heads import Head, find_heads, levels_for
from ogame_bot.planner.formulas.costs import cost_at
from ogame_bot.planner.paths import Path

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
    expedition slots, then spend only what the paths do not need on cargo ships, then on the
    shipyard sinks.

    Pathfinders come first and take what they need. Of what is left, the cost of the next
    research step still to start and of this planet's next building step still to start (the
    one after the job now running, if any) is kept back (the reserve); cargo and sinks spend
    the rest. Cargo stops once the account's docked cargo
    capacity reaches expedition slots x max find x (1 + margin); only then do the sinks run,
    in list order, each up to its target amount on that planet.

    Slots come from `fleet`, which reads the research (home) planet: only that planet tops up
    pathfinders, from its own docked count and the in-flight expeditions. Cargo ships out on
    a mission are not visible (`FleetStatus.ships` is what is docked), so they do not count
    toward the cap.
    """

    def __init__(self, fleet: FleetStatusSource, allocation: AllocationConfig | None = None):
        self._fleet = fleet
        self._allocation = allocation or AllocationConfig()

    async def run(self, account: Account, now: float) -> tuple[ExecutedOrder, ...]:
        """Orders the game accepted this tick."""
        astro = account.research.get(ASTROPHYSICS)
        if astro is None or astro.level < 1:
            return ()
        status = await self._status()
        cap = _CargoCap.of(account, self._allocation, status)
        reserves = _reserves(account)
        orders: list[ExecutedOrder] = []
        explorers_ordered = 0
        for planet in account.planets.values():
            if not _shipyard_free(planet):
                continue
            stock = planet.stock
            wanted = 0
            if planet.id == account.research_planet_id:  # the planet `fleet` reads
                wanted = _explorer_wanted(planet, explorers_ordered, status)
            pathfinders = await _place(planet, EXPLORER, wanted, stock)
            if pathfinders is not None:
                orders.append(pathfinders)
                stock = stock - planet.ships[EXPLORER].cost(pathfinders.amount)
                explorers_ordered += pathfinders.amount
            available = surplus(stock, reserves.get(planet.id, Amounts()))
            orders.extend(await self._spend(planet, available, cap))
        return tuple(orders)

    async def _status(self) -> FleetStatus | None:
        try:
            return await self._fleet.fleet_status()
        except GameError as exc:
            logger.warning("standing: fleet status unreadable, no pathfinders or cargo: %s", exc)
            return None

    async def _spend(
        self, planet: Planet, available: Amounts, cap: "_CargoCap"
    ) -> list[ExecutedOrder]:
        """Cargo up to the cap, then the sinks, all within `available`."""
        orders: list[ExecutedOrder] = []
        cargo_key = _cargo_key(planet)
        if cargo_key is None or not cap.known:
            return orders
        per_ship = cap.per_ship(planet, cargo_key)
        cargo = await _place(planet, cargo_key, cap.missing(per_ship), available)
        if cargo is not None:
            orders.append(cargo)
            available = available - planet.ships[cargo_key].cost(cargo.amount)
            cap.add_ordered(cargo.amount * per_ship)
        if cap.missing(per_ship) > 0:
            return orders
        for sink in self._allocation.shipyard_sinks:
            order = await _fill_sink(planet, sink.key, sink.amount, available)
            if order is not None:
                orders.append(order)
                available = available - planet.ships[sink.key].cost(order.amount)
        return orders


class _CargoCap:
    """The account-wide cargo saturation cap and the capacity owned or ordered so far."""

    def __init__(self, target: float | None, owned: float, hyperspace_level: int) -> None:
        self._target = target
        self._capacity = owned
        self._hyperspace = hyperspace_level

    @classmethod
    def of(
        cls, account: Account, config: AllocationConfig, status: FleetStatus | None
    ) -> "_CargoCap":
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


def _explorer_wanted(planet: Planet, explorers_ordered: int, status: FleetStatus | None) -> int:
    explorer = planet.ships.get(EXPLORER)
    if status is None or explorer is None or not explorer.requirements_met():
        return 0
    slots = min(status.expeditions_max, status.fleets_max)
    return slots - (explorer.amount + status.expeditions_used + explorers_ordered)


def _reserves(account: Account) -> dict[int, Amounts]:
    """What the paths still have to pay, by paying planet: for the research queue and each
    planet's building queue, the cost of the first step still to start. While a job runs,
    that is the step after it, so the resources are there when the queue frees."""
    if account.research_path is None or account.research_planet_id not in account.planets:
        return {}
    progress, view = account.progress(), account.world_view()
    reserves: dict[int, Amounts] = {}
    for head in find_heads(account.path_set(), progress, view):
        if head.step.queue is QueueKind.SHIPYARD:
            continue
        cost = _next_to_start_cost(account, head, progress.done, levels_for(view, head.planet_id))
        if cost is not None:
            reserves[head.planet_id] = reserves.get(head.planet_id, Amounts()) + cost
    return reserves


def _next_to_start_cost(
    account: Account, head: Head, done: frozenset[StepRef], levels: dict[str, int]
) -> Amounts | None:
    """Cost of the first step from `head` on (same queue) that is neither done nor reached once
    the job running in that queue finishes; None when the path has none left."""
    queue = head.step.queue
    for job in account.planet(head.planet_id).queued_jobs():
        if job.queue is queue and job.item == head.step.item:
            levels[job.item] = job.level_or_amount
    path = _path_of(account, head)
    for step in path.steps[head.index :]:
        level = levels.get(step.item, 0)
        if step.queue is queue and StepRef(path.scope, step.id) not in done and level < step.target:
            return cost_at(account.rules.spec(step.item), level + 1)
    return None


def _path_of(account: Account, head: Head) -> Path:
    if head.step.queue is QueueKind.RESEARCH:
        return account.path_set().research
    return account.path_set().planets[head.planet_id]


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


async def _fill_sink(
    planet: Planet, key: str, target: int, available: Amounts
) -> ExecutedOrder | None:
    """Build up to `target` of `key` on `planet`, within `available`."""
    ship = planet.ships.get(key)
    if key in FORBIDDEN_BUILD_KEYS or ship is None or not ship.requirements_met():
        return None
    return await _place(planet, key, target - ship.amount, available)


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

"""Standing shipyard orders: cargo ships and the pathfinders that fill the expedition slots.

They run before path dispatch each tick. The bot builds nothing else on its own (no combat
ships, no probes), by construction: only the items named here are ever ordered.
"""

import logging
from dataclasses import dataclass
from typing import Protocol

from ogame_bot.domain.account import Account
from ogame_bot.domain.allocation import (
    AllocationConfig,
    surplus,
)
from ogame_bot.domain.cargo_budget import CargoBudget
from ogame_bot.domain.cargo_cap import CargoCap, CargoPriority, cargo_priority
from ogame_bot.domain.fleet_census import CensusReader, FleetCensus
from ogame_bot.domain.items import ShipType
from ogame_bot.domain.path_runner import ExecutedOrder
from ogame_bot.domain.planet import Planet
from ogame_bot.domain.ship_keys import CARGO_KEYS, EXPLORER, FORBIDDEN_BUILD_KEYS
from ogame_bot.game.contracts import FleetStatus
from ogame_bot.game.errors import GameActionError, GameError
from ogame_bot.planner.contracts import Amounts, QueueKind
from ogame_bot.planner.dispatch_heads import find_heads
from ogame_bot.planner.next_step import PlanWorld, pending_steps
from ogame_bot.planner.paths import is_auto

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

    Slots come from `fleet`, which reads the research (home) planet: only that planet orders
    pathfinders. With a `census` reader the cap and the pathfinder top-up count the whole fleet,
    docked and in flight; without it, or when the movements cannot be read, the cap counts the
    docked cargo and the top-up the home planet's pathfinders plus the expeditions out.
    """

    def __init__(
        self,
        fleet: FleetStatusSource,
        allocation: AllocationConfig | None = None,
        census: CensusReader | None = None,
    ):
        self._fleet = fleet
        self._allocation = allocation or AllocationConfig()
        self._census = census
        self._budget = CargoBudget(self._allocation.cargo_share)
        self.priority: CargoPriority | None = None
        """Set by `run` while `cargo_first` holds the shipyard for cargo: owned and target."""

    async def run(self, account: Account, now: float) -> tuple[ExecutedOrder, ...]:
        """Orders the game accepted this tick."""
        astro = account.research.get(ASTROPHYSICS)
        if astro is None or astro.level < 1:
            self.priority = None
            return ()
        status = await self._status()
        census = await self._census.read(account, status) if self._census is not None else None
        cap = CargoCap.of(account, self._allocation, status, census)
        reserves = _reserves(account)
        orders: list[ExecutedOrder] = []
        explorers_ordered = 0
        auto_shipyard = _auto_shipyard_planets(account)
        for planet in account.planets.values():
            if planet.id in auto_shipyard or not _shipyard_free(planet):
                continue
            stock = planet.stock
            wanted = 0
            if planet.id == account.research_planet_id:  # the planet `fleet` reads
                wanted = _explorer_wanted(planet, explorers_ordered, status, census)
            pathfinders = await _place(planet, EXPLORER, wanted, stock)
            if pathfinders is not None:
                orders.append(pathfinders)
                stock = stock - planet.ships[EXPLORER].cost(pathfinders.amount)
                explorers_ordered += pathfinders.amount
            reserve = reserves.get(planet.id, Amounts())
            orders.extend(await self._spend(planet, _Funds(stock, reserve), cap, now))
        self.priority = cargo_priority(
            self._allocation, cap, any(_cargo_key(p) for p in account.planets.values())
        )
        return tuple(orders)

    async def _status(self) -> FleetStatus | None:
        try:
            return await self._fleet.fleet_status()
        except GameError as exc:
            logger.warning("standing: fleet status unreadable, no pathfinders or cargo: %s", exc)
            return None

    async def _spend(
        self, planet: Planet, funds: "_Funds", cap: "CargoCap", now: float
    ) -> list[ExecutedOrder]:
        """Cargo up to the cap, then the sinks (only what the reserve leaves)."""
        orders: list[ExecutedOrder] = []
        cargo_key = _cargo_key(planet)
        if cargo_key is None or not cap.known:
            return orders
        per_ship = cap.per_ship(planet, cargo_key)
        stock = funds.stock
        first = self._allocation.cargo_first and cap.missing(per_ship) > 0
        available = self._cargo_available(planet, funds, first, now)
        if available is None:
            return orders
        wanted = min(cap.missing(per_ship), self._allocation.max_per_order[cargo_key])
        cargo = await _place(planet, cargo_key, wanted, available)
        if cargo is not None:
            orders.append(cargo)
            spent = planet.ships[cargo_key].cost(cargo.amount)
            stock = stock - spent
            self._budget.spend(planet.id, spent)
            cap.add_ordered(cargo.amount * per_ship)
        if cap.missing(per_ship) > 0:
            return orders
        available = surplus(stock, funds.reserve)
        for sink in self._allocation.shipyard_sinks:
            order = await _fill_sink(planet, sink.key, sink.amount, available)
            if order is not None:
                orders.append(order)
                available = available - planet.ships[sink.key].cost(order.amount)
        return orders

    def _cargo_available(
        self, planet: Planet, funds: "_Funds", first: bool, now: float
    ) -> Amounts | None:
        """What cargo may spend: with priority (`first`), the whole stock, or only the planet's
        `cargo_share` budget when that is below 1; else what the reserve leaves. None: the
        budget cannot be read this tick (no storage capacity reported), so no cargo."""
        if not first:
            return surplus(funds.stock, funds.reserve)
        if self._allocation.cargo_share >= 1:
            return funds.stock
        economy = planet.economy()
        if economy is None:
            logger.debug("standing: planet %s economy not reported, no cargo", planet.id)
            return None
        self._budget.accrue(planet.id, economy.rate, now)
        return self._budget.available(planet.id, funds.stock)


@dataclass(frozen=True)
class _Funds:
    """What a planet may spend: its stock after the pathfinders and what the paths reserve."""

    stock: Amounts
    reserve: Amounts


def _explorer_wanted(
    planet: Planet, explorers_ordered: int, status: FleetStatus | None, census: FleetCensus | None
) -> int:
    """Pathfinders to order: the slots minus the pathfinders owned. Owned is the census total
    (docked anywhere plus in flight); when in flight is unknown, this planet's docked ones plus
    one per expedition out."""
    explorer = planet.ships.get(EXPLORER)
    if status is None or explorer is None or not explorer.requirements_met():
        return 0
    slots = min(status.expeditions_max, status.fleets_max)
    if census is not None and census.in_flight_known:
        owned = census.total(EXPLORER)
    else:
        owned = explorer.amount + status.expeditions_used
    return slots - (owned + explorers_ordered)


def _reserves(account: Account) -> dict[int, Amounts]:
    """What the paths still have to pay, by paying planet: for the research queue and each
    planet's building queue, the cost of the first base-path step still to start (while a job
    runs, the step after it, so the resources are there when the queue frees). An auto building
    step at the head of the extended paths, such as a storage, is reserved on top of it."""
    if account.research_path is None or account.research_planet_id not in account.planets:
        return {}
    rules, view, queued = account.rules, account.world_view(), account.queued_jobs()
    progress = account.progress()
    steps = pending_steps(rules, PlanWorld(account.base_path_set(), progress, view, queued))
    if account.auto_plan() is not None:
        extended = pending_steps(rules, PlanWorld(account.path_set(), progress, view, queued))
        steps += tuple(step for step in extended if is_auto(step.ref))
    reserves: dict[int, Amounts] = {}
    for step in steps:
        reserves[step.planet_id] = reserves.get(step.planet_id, Amounts()) + step.cost
    return reserves


def _auto_shipyard_planets(account: Account) -> frozenset[int]:
    """Planets whose shipyard head is an auto step: the satellites go first there."""
    if account.auto_plan() is None:
        return frozenset()
    heads = find_heads(account.path_set(), account.progress(), account.world_view())
    return frozenset(
        h.planet_id for h in heads if h.step.queue is QueueKind.SHIPYARD and is_auto(h.ref)
    )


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

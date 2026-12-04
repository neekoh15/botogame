"""Expedition policy: which ships go on each free expedition slot, and the dispatcher sending them.

`plan_expeditions` is pure. `ExpeditionDispatcher` reads the status through a `FleetPort`, plans
and sends; the port adapter over the real game is `live_fleet.LiveFleetPort`.
"""

import logging
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Protocol

from ogame_bot.domain.ship_keys import CARGO_KEYS, EXPLORER
from ogame_bot.game.contracts import (
    ActionResult,
    Catalog,
    Coords,
    FleetStatus,
    GameActionError,
    TechId,
)
from ogame_bot.game.fuel import ERROR_KEY, INSUFFICIENT_FUEL

logger = logging.getLogger(__name__)

PROBE = "espionageProbe"
REFUSAL_BACKOFF_SECONDS = 600.0
TRANSIENT_REFUSALS = ("LOCA_ERROR_INQUIRY_NOT_WORKED_TRYAGAIN",)
"""Refusals the game means as "try again" (e.g. a token raced by another order): the next
tick retries them, with no backoff."""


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


@dataclass(frozen=True)
class SentExpedition:
    """An expedition that the game accepted."""

    plan: ExpeditionPlan
    target: Coords


class FleetPort(Protocol):
    """What the dispatcher needs from the game, bound to ONE planet."""

    async def fleet_status(self) -> FleetStatus:
        """Slots in use and the ships docked on the planet."""
        ...

    async def send_expedition(
        self, ships: Mapping[TechId, int], target_coords: Coords, policy: ExpeditionPolicy
    ) -> ActionResult:
        """Send `ships` on an expedition to `target_coords`; a refusal is a not-ok result."""
        ...


def free_slots(status: FleetStatus) -> int:
    """Expeditions that can start now: bound by both the expedition and the fleet slots."""
    return min(
        status.expeditions_max - status.expeditions_used,
        status.fleets_max - status.fleets_used,
    )


def _single_slot_plan(
    status: FleetStatus, policy: ExpeditionPolicy, catalog: Catalog
) -> tuple[ExpeditionPlan, ...]:
    excluded = {catalog.resolve(key).id for key in policy.single_slot_excluded}
    ships = {ship: n for ship, n in status.ships.items() if n > 0 and ship not in excluded}
    carriers = {catalog.resolve(key).id for key in (EXPLORER, *policy.cargo_keys)}
    return (ExpeditionPlan(ships),) if carriers & ships.keys() else ()


def _best_combat(
    docked: Mapping[TechId, int], policy: ExpeditionPolicy, catalog: Catalog
) -> TechId | None:
    for key in policy.combat_priority:
        ship = catalog.resolve(key).id
        if docked.get(ship, 0) > 0:
            return ship
    return None


def _one_expedition(
    docked: Mapping[TechId, int], slots_left: int, policy: ExpeditionPolicy, catalog: Catalog
) -> dict[TechId, int]:
    """Ships for the next expedition out of `docked`, with `slots_left` slots still to fill."""
    explorer = catalog.resolve(EXPLORER).id
    ships: dict[TechId, int] = {}
    has_explorer = docked.get(explorer, 0) > 0
    if has_explorer:
        ships[explorer] = 1
    combat = _best_combat(docked, policy, catalog)
    if combat is not None:
        ships[combat] = 1
    probe = catalog.resolve(PROBE).id
    if docked.get(probe, 0) > 0:
        ships[probe] = 1
    shared = [explorer, *(catalog.resolve(key).id for key in policy.cargo_keys)]
    carries = has_explorer
    for ship in shared:
        spare = docked.get(ship, 0) - ships.get(ship, 0)
        floor = 0 if ship == explorer else 1  # a cargo is never held back: it fills a slot
        share = max(floor, spare // slots_left) if slots_left > 1 else spare
        share = min(share, spare)
        if share > 0:
            ships[ship] = ships.get(ship, 0) + share
            carries = carries or ship != explorer
    return ships if carries else {}


def _multi_slot_plans(
    status: FleetStatus, free: int, policy: ExpeditionPolicy, catalog: Catalog
) -> tuple[ExpeditionPlan, ...]:
    docked = {ship: n for ship, n in status.ships.items() if n > 0}
    plans: list[ExpeditionPlan] = []
    for slots_left in range(free, 0, -1):
        ships = _one_expedition(docked, slots_left, policy, catalog)
        if not ships:
            break
        plans.append(ExpeditionPlan(ships))
        for ship, count in ships.items():
            docked[ship] -= count
    return tuple(plans)


def plan_expeditions(
    status: FleetStatus, policy: ExpeditionPolicy, catalog: Catalog
) -> tuple[ExpeditionPlan, ...]:
    """One plan per expedition to send now, in send order (see the policy in the module docs).

    Single-slot capacity (`min(expeditions_max, fleets_max) == 1`): everything that flies except
    the excluded ships. Otherwise each expedition takes 1 explorer, the best combat ship, 1 probe
    and an even share of the cargo and extra explorers over the slots still to fill; the last
    takes the rest.
    No expedition leaves without cargo or an explorer, in either regime.
    """
    free = free_slots(status)
    if free <= 0:
        return ()
    if min(status.expeditions_max, status.fleets_max) == 1:
        return _single_slot_plan(status, policy, catalog)
    return _multi_slot_plans(status, free, policy, catalog)


class ExpeditionDispatcher:
    """Keeps the free expedition slots of one planet busy, following the policy.

    After a refusal it sends nothing until the fleet status changes or `REFUSAL_BACKOFF_SECONDS`
    pass, so a standing refusal (e.g. no Astrophysics) is not retried every tick.
    """

    def __init__(
        self,
        port: FleetPort,
        policy: ExpeditionPolicy,
        home_coords: Coords,
        catalog: Catalog,
        clock: Callable[[], float] = time.monotonic,
        astrophysics_level: Callable[[], int] | None = None,
    ) -> None:
        self._port = port
        self._policy = policy
        self._catalog = catalog
        self._clock = clock
        self._astrophysics_level = astrophysics_level
        self._target = Coords(
            home_coords.galaxy, home_coords.system, policy.position, home_coords.kind
        )
        self._refused_status: FleetStatus | None = None
        self._fuel_wait: int | None = None  # fuel the last tick waited for
        self._retry_at = 0.0

    def _backing_off(self, status: FleetStatus) -> bool:
        return status == self._refused_status and self._clock() < self._retry_at

    def _remember_refusal(self, status: FleetStatus) -> None:
        self._refused_status = status
        self._retry_at = self._clock() + REFUSAL_BACKOFF_SECONDS

    def _on_refused(self, result: ActionResult, status: FleetStatus, plan: ExpeditionPlan) -> None:
        """Log a refusal and decide the retry: no deuterium or a "try again" waits for the next
        tick; anything else backs off. A fuel wait is logged once per change of the fuel needed."""
        if result.raw.get(ERROR_KEY) == INSUFFICIENT_FUEL:
            needed = result.raw.get("needed")
            if needed != self._fuel_wait:
                logger.warning("expedition waits: %s; ships %s", result.message, dict(plan.ships))
            self._fuel_wait = needed
            return
        logger.warning("expedition refused: %s; ships %s", result.message, dict(plan.ships))
        if not _transient(result.message):
            self._remember_refusal(status)

    async def advance(self) -> tuple[SentExpedition, ...]:
        """Plan from the current status and send each plan in order.

        Sends nothing without Astrophysics (when `astrophysics_level` is given), without
        expedition slots or while backing off a refusal. Stops this tick at the first refusal or
        game error, and returns what was already sent.
        """
        if self._astrophysics_level is not None and self._astrophysics_level() <= 0:
            return ()  # the game refuses expeditions without Astrophysics, whatever the slots say
        status = await self._port.fleet_status()
        if status.expeditions_max <= 0 or self._backing_off(status):
            return ()
        sent: list[SentExpedition] = []
        for plan in plan_expeditions(status, self._policy, self._catalog):
            try:
                result = await self._port.send_expedition(plan.ships, self._target, self._policy)
            except GameActionError as err:
                logger.warning("expedition failed: %s; ships %s", err.message, dict(plan.ships))
                self._remember_refusal(status)
                break
            if not result.ok:
                self._on_refused(result, status, plan)
                break
            self._fuel_wait = None
            logger.info("expedition sent to %s: ships %s", self._target, dict(plan.ships))
            sent.append(SentExpedition(plan, self._target))
        return tuple(sent)


def _transient(message: str) -> bool:
    """Whether a refusal is the game's "try again", retried next tick instead of backed off."""
    return any(marker in message for marker in TRANSIENT_REFUSALS)

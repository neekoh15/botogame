"""Fleet operations: validate a target, dispatch a fleet, recall a fleet in flight.

All functions take the injected `GameClient`; `planet_id` None = the selected (origin) planet.
Game refusals (slots full, bash limit, invalid target) surface as `GameActionError` with the
game's message, except in `send_fleet`, which turns a refused *pre-check* (`check_target`) into a
not-ok result; a refusal of the dispatch POST itself propagates (policy in `_calls`). Pure
parameter building lives here too: `FleetOrder` is already validated, this module only maps it
to the form fields in `endpoints`.
"""

import logging
from collections.abc import Mapping
from typing import Any

from ogame_bot.game._calls import post_endpoint, to_result
from ogame_bot.game.contracts import (
    ActionResult,
    Catalog,
    Coords,
    FleetOrder,
    GameActionError,
    GameClient,
    Mission,
    TargetCheck,
    TechCategory,
    TechId,
)
from ogame_bot.game.endpoints import (
    CHECK_TARGET,
    FIELD_COLONY_SHIP,
    FIELD_CRYSTAL,
    FIELD_DEUTERIUM,
    FIELD_FLEET_ID,
    FIELD_FOOD,
    FIELD_GALAXY,
    FIELD_HOLDING_TIME,
    FIELD_LOOT_FOOD_ON_ATTACK,
    FIELD_METAL,
    FIELD_MISSION,
    FIELD_POSITION,
    FIELD_PRIO_CRYSTAL,
    FIELD_PRIO_DEUTERIUM,
    FIELD_PRIO_FOOD,
    FIELD_PRIO_METAL,
    FIELD_RECYCLER,
    FIELD_RETREAT_AFTER_DEFENDER_RETREAT,
    FIELD_SPEED,
    FIELD_SYSTEM,
    FIELD_TARGET_TYPE,
    FIELD_UNION,
    FLAG_OFF,
    FLAG_ON,
    PRIO_CRYSTAL,
    PRIO_DEUTERIUM,
    PRIO_FOOD,
    PRIO_METAL,
    RECALL_FLEET,
    SEND_FLEET,
    ship_field,
)
from ogame_bot.game.fuel import ERROR_KEY, INSUFFICIENT_FUEL, fleet_fuel
from ogame_bot.game.fuel_page import get_fleet_dispatch
from ogame_bot.game.models import HOLDING_MISSIONS

logger = logging.getLogger(__name__)

NO_UNION = 0
NO_HOLDING_TIME = 0
COLONY_SHIP_KEYS = ("colonyShip",)
RECYCLER_KEYS = ("recycler",)
# Catalog keys of the ships that set checkTarget's `cs` / `recycler` flags, like the game's own
# `fetchTargetPlayerData`. Adding another recycler-type ship is a one-line change here.


def _ship_fields(ships: Mapping[TechId, int]) -> dict[str, int]:
    return {ship_field(ship_id): count for ship_id, count in ships.items()}


def _require_ships(catalog: Catalog, ships: Mapping[TechId, int]) -> None:
    for ref in ships:
        if catalog.resolve(ref).category is not TechCategory.SHIP:
            raise ValueError(f"{ref} is not a ship and cannot be sent in a fleet")


def _target_fields(target: Coords) -> dict[str, int]:
    return {
        FIELD_GALAXY: target.galaxy,
        FIELD_SYSTEM: target.system,
        FIELD_POSITION: target.position,
        FIELD_TARGET_TYPE: int(target.kind),
    }


def _parse_missions(orders: Any) -> tuple[Mission, ...]:
    """Missions the game offers. `orders` is indexed by mission id (the game tests
    `orders[missionId] === true`): a `{"<n>": true}` map or a list whose true indices
    count. Numbers `Mission` does not know are skipped."""
    if isinstance(orders, Mapping):
        offered = orders.items()
    else:
        offered = enumerate(orders or [])
    numbers = [int(key) for key, flag in offered if flag is True]
    known = {int(m) for m in Mission}
    return tuple(Mission(n) for n in numbers if n in known)


def _holds_any(catalog: Catalog, ships: Mapping[TechId, int], keys: tuple[str, ...]) -> bool:
    ids = {catalog.resolve(key).id for key in keys}
    return any(catalog.resolve(ref).id in ids for ref in ships)


async def check_target(
    client: GameClient,
    catalog: Catalog,
    target: Coords,
    ships: Mapping[TechId, int],
    *,
    planet_id: int | None = None,
) -> TargetCheck:
    """Ask the game whether `ships` can go to `target` (`endpoints.CHECK_TARGET`); sends nothing.

    Maps `targetInhabited`, `targetPlayerName`, `targetIsStrong`, `targetIsOutlaw` and `orders`
    (available missions; numbers `Mission` does not know are skipped) into
    `TargetCheck`. An invalid target raises `GameActionError`.
    """
    form = {**_target_fields(target), FIELD_UNION: NO_UNION, **_ship_fields(ships)}
    if _holds_any(catalog, ships, COLONY_SHIP_KEYS):
        form[FIELD_COLONY_SHIP] = FLAG_ON
    if _holds_any(catalog, ships, RECYCLER_KEYS):
        form[FIELD_RECYCLER] = FLAG_ON
    raw = await post_endpoint(client, CHECK_TARGET, form, planet_id=planet_id)
    return TargetCheck(
        inhabited=bool(raw.get("targetInhabited")),
        player_name=raw.get("targetPlayerName") or None,
        is_strong=bool(raw.get("targetIsStrong")),
        is_outlaw=bool(raw.get("targetIsOutlaw")),
        missions=_parse_missions(raw.get("orders")),
        raw=raw,
    )


def _send_form(order: FleetOrder) -> dict[str, int]:
    cargo = order.cargo
    union = NO_UNION if order.union_id is None else order.union_id
    holds = order.mission in HOLDING_MISSIONS and order.holding_hours is not None
    holding = order.holding_hours if holds else NO_HOLDING_TIME
    form = {
        **_ship_fields(order.ships),
        **_target_fields(order.target),
        FIELD_METAL: cargo.metal,
        FIELD_CRYSTAL: cargo.crystal,
        FIELD_DEUTERIUM: cargo.deuterium,
        FIELD_PRIO_METAL: PRIO_METAL,
        FIELD_PRIO_CRYSTAL: PRIO_CRYSTAL,
        FIELD_PRIO_DEUTERIUM: PRIO_DEUTERIUM,
        FIELD_PRIO_FOOD: PRIO_FOOD,
        FIELD_MISSION: int(order.mission),
        FIELD_SPEED: order.speed,
        FIELD_RETREAT_AFTER_DEFENDER_RETREAT: FLAG_OFF,
        FIELD_LOOT_FOOD_ON_ATTACK: FLAG_OFF,
        FIELD_UNION: union,
        FIELD_HOLDING_TIME: holding,
    }
    if cargo.food is not None:
        form[FIELD_FOOD] = cargo.food
    return form


async def _fuel_shortage(
    client: GameClient, order: FleetOrder, planet_id: int | None
) -> tuple[int, ActionResult | None]:
    """The fuel the game charges for `order` and, when the planet's deuterium falls short, the
    not-ok result that refuses the send."""
    page = await get_fleet_dispatch(client, planet_id=planet_id)
    fuel = fleet_fuel(page, order)
    if fuel <= page.deuterium:
        return fuel, None
    message = f"falta deuterio para el combustible: necesita {fuel}, hay {page.deuterium}"
    raw = {ERROR_KEY: INSUFFICIENT_FUEL, "needed": fuel, "available": page.deuterium}
    return fuel, ActionResult(ok=False, message=message, raw=raw)


async def send_fleet(
    client: GameClient,
    catalog: Catalog,
    order: FleetOrder,
    *,
    planet_id: int | None = None,
) -> ActionResult:
    """Dispatch `order` (`endpoints.SEND_FLEET`).

    Every ship id must resolve through `catalog` to a SHIP tech (else `ValueError` /
    `UnknownTechError`, before any request). `check_target` runs first; an invalid target or a
    mission the game does not offer gives a not-ok `ActionResult` and nothing is sent. So does a
    planet short of the deuterium `fuel.fleet_fuel` computes (`raw[ERROR_KEY] == INSUFFICIENT_FUEL`;
    the fleetdispatch page is read once for it). Form:
    `am<shipId>` per ship, galaxy/system/position/type, mission, speed (percent 10..100, which
    is what the game's own form sends in `speedPercent`), metal/crystal/deuterium (food only
    when `cargo.food` is not None), the `prio*` defaults, `holdingtime` from
    `order.holding_hours` and `union` from `order.union_id` (0 when None). The bash-warning
    `force` flag is never sent.
    """
    _require_ships(catalog, order.ships)
    # The page GET renders a fresh token: it must come before checkTarget, whose newAjaxToken
    # is the one sendFleet then uses.
    fuel, shortage = await _fuel_shortage(client, order, planet_id)
    if shortage is not None:
        return shortage
    try:
        check = await check_target(client, catalog, order.target, order.ships, planet_id=planet_id)
    except GameActionError as err:
        return ActionResult(ok=False, message=err.message, raw=err.raw)
    if order.mission not in check.missions:
        return ActionResult(
            ok=False,
            message=f"mission {order.mission.name} is not available for this target",
            raw=check.raw,
        )
    raw = await post_endpoint(client, SEND_FLEET, _send_form(order), planet_id=planet_id)
    result = to_result(raw)
    if result.ok:
        mission = order.mission.name
        logger.info(
            "flota enviada (%s a %s): combustible calculado %d", mission, order.target, fuel
        )
    return result


async def recall_fleet(
    client: GameClient, fleet_id: int, *, planet_id: int | None = None
) -> ActionResult:
    """Recall a fleet in flight (`endpoints.RECALL_FLEET`); `fleet_id` comes from
    `events.get_event_snapshot` (`FleetEvent.fleet_id`)."""
    raw = await post_endpoint(client, RECALL_FLEET, {FIELD_FLEET_ID: fleet_id}, planet_id=planet_id)
    return to_result(raw)

"""Fleet operations: validate a target, dispatch a fleet, recall a fleet in flight.

All functions take the injected `GameClient`; `planet_id` None = the selected (origin) planet.
Game refusals (slots full, bash limit, invalid target) surface as `GameActionError` with the
game's message. Pure parameter building lives here too: `FleetOrder` is already validated, this
module only maps it to the form fields in `endpoints`.
"""

from collections.abc import Mapping

from ogame_bot.game.contracts import (
    ActionResult,
    Catalog,
    Coords,
    FleetOrder,
    GameClient,
    TargetCheck,
    TechId,
)


async def check_target(
    client: GameClient,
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
    raise NotImplementedError


async def send_fleet(
    client: GameClient,
    catalog: Catalog,
    order: FleetOrder,
    *,
    planet_id: int | None = None,
) -> ActionResult:
    """Dispatch `order` (`endpoints.SEND_FLEET`).

    Every ship id is resolved through `catalog` and must be in category SHIP (else `ValueError`
    / `UnknownTechError`). Form: `am<shipId>` per ship, galaxy/system/position/type, mission,
    speed, metal/crystal/deuterium (food only when `cargo.food` is not None), the `prio*`
    defaults, `holdingtime` from `order.holding_hours` and `union` from `order.union_id` (0 when
    None). The bash-warning `force` flag is never sent. The caller may `check_target` first to
    confirm the mission is offered.
    """
    raise NotImplementedError


async def recall_fleet(
    client: GameClient, fleet_id: int, *, planet_id: int | None = None
) -> ActionResult:
    """Recall a fleet in flight (`endpoints.RECALL_FLEET`); `fleet_id` comes from
    `state.get_fleet_events` (`FleetEvent.fleet_id`)."""
    raise NotImplementedError

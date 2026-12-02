"""Fleet operations: validate a target, dispatch a fleet, recall a fleet in flight.

All functions take the injected `GameClient`; `planet_id` None = the selected (origin) planet.
Game refusals (slots full, bash limit, invalid target) surface as `GameActionError` with the
game's message. Pure parameter building lives here too: `FleetOrder` is already validated, this
module only maps it to the form fields in `endpoints`.
"""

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
    ships: dict[TechId, int],
    *,
    planet_id: int | None = None,
) -> TargetCheck:
    """Ask the game whether `ships` can go to `target` (`endpoints.CHECK_TARGET`); sends nothing.

    Maps `targetInhabited`, `targetPlayerName`, `targetIsStrong`, `targetIsOutlaw` and `orders`
    (available missions) into `TargetCheck`. An invalid target raises `GameActionError`.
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
    speed, metal/crystal/deuterium (food only when `cargo.food` is not None) and the fixed
    `union`/`holdingtime` defaults. The bash-warning `force` flag is never sent.
    """
    raise NotImplementedError


async def recall_fleet(
    client: GameClient, fleet_id: int, *, planet_id: int | None = None
) -> ActionResult:
    """Recall a fleet in flight by its movement id (`endpoints.RECALL_FLEET`)."""
    raise NotImplementedError

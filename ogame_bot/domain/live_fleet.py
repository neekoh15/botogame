"""`FleetPort` over the real game: wraps `game.fleet_status` and `game.fleet` for one planet."""

from collections.abc import Mapping

from ogame_bot.domain.expeditions import ExpeditionPolicy
from ogame_bot.game.contracts import (
    ActionResult,
    Catalog,
    Coords,
    FleetOrder,
    FleetStatus,
    GameClient,
    Mission,
    TechId,
)
from ogame_bot.game.fleet import send_fleet
from ogame_bot.game.fleet_movements import FleetMovement, get_fleet_movements
from ogame_bot.game.fleet_status import get_fleet_status


class LiveFleetPort:
    """Implements `FleetPort` for the planet `planet_id` using the injected client and catalog."""

    def __init__(self, client: GameClient, catalog: Catalog, planet_id: int) -> None:
        self.client = client
        self.catalog = catalog
        self.planet_id = planet_id

    async def fleet_status(self) -> FleetStatus:
        return await get_fleet_status(self.client, planet_id=self.planet_id)

    async def send_expedition(
        self, ships: Mapping[TechId, int], target_coords: Coords, policy: ExpeditionPolicy
    ) -> ActionResult:
        """`send_fleet` runs `check_target` first; a refused pre-check is a not-ok result."""
        order = FleetOrder(
            ships=ships,
            target=target_coords,
            mission=Mission.EXPEDITION,
            speed=policy.speed,
            holding_hours=policy.holding_hours,
        )
        return await send_fleet(self.client, self.catalog, order, planet_id=self.planet_id)


class LiveMovements:
    """`MovementSource` over the real game: the own fleets in flight."""

    def __init__(self, client: GameClient, catalog: Catalog) -> None:
        self._client = client
        self._catalog = catalog

    async def fleet_movements(self) -> tuple[FleetMovement, ...]:
        return await get_fleet_movements(self._client, self._catalog)

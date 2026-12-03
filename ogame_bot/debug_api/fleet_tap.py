"""Remembers the last fleet status the bot read, so the debug API costs no request."""

from collections.abc import Mapping

from ogame_bot.domain.expeditions import ExpeditionPolicy, FleetPort
from ogame_bot.game.models import ActionResult, Coords, FleetStatus, TechId


class FleetStatusTap:
    """A `FleetPort` that delegates to `inner` and keeps the last status it returned."""

    def __init__(self, inner: FleetPort) -> None:
        self._inner = inner
        self.last: FleetStatus | None = None

    async def fleet_status(self) -> FleetStatus:
        """The inner port's status, remembered."""
        self.last = await self._inner.fleet_status()
        return self.last

    async def send_expedition(
        self, ships: Mapping[TechId, int], target_coords: Coords, policy: ExpeditionPolicy
    ) -> ActionResult:
        """Delegated untouched."""
        return await self._inner.send_expedition(ships, target_coords, policy)

"""Remembers the last fleet status the bot already read, so the status line costs no request."""

from collections.abc import Mapping
from dataclasses import dataclass

from ogame_bot.domain.expeditions import ExpeditionPolicy, FleetPort
from ogame_bot.game.contracts import ActionResult, Coords, FleetStatus, TechId


@dataclass(frozen=True)
class ExpeditionSlots:
    """Expeditions in flight and the most the account can run."""

    used: int
    max: int


class FleetStatusProbe:
    """A `FleetPort` that delegates to `inner` and keeps the last status it returned."""

    def __init__(self, inner: FleetPort) -> None:
        self._inner = inner
        self._last: FleetStatus | None = None

    @property
    def last(self) -> FleetStatus | None:
        """The last status read; None before the first read."""
        return self._last

    async def fleet_status(self) -> FleetStatus:
        """The inner port's status, remembered."""
        self._last = await self._inner.fleet_status()
        return self._last

    async def send_expedition(
        self, ships: Mapping[TechId, int], target_coords: Coords, policy: ExpeditionPolicy
    ) -> ActionResult:
        """Delegated untouched."""
        return await self._inner.send_expedition(ships, target_coords, policy)

    def slots(self) -> ExpeditionSlots | None:
        """The expedition slots of the last status read; None before the first read."""
        if self._last is None:
            return None
        return ExpeditionSlots(self._last.expeditions_used, self._last.expeditions_max)

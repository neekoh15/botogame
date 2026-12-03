"""A planet: its params, its items, its stock and its own building/shipyard path."""

from dataclasses import dataclass
from typing import TYPE_CHECKING

from ogame_bot.domain.items import Building, DefenseType, Item, ShipType, record_states
from ogame_bot.domain.ports import GamePort, ItemContext
from ogame_bot.game.contracts import Coords, TechCategory
from ogame_bot.game.models import PerResource
from ogame_bot.planner.auto.contracts import PlanetEconomy
from ogame_bot.planner.contracts import (
    Amounts,
    ItemKey,
    Path,
    PathSetProgress,
    PlanetParams,
    PlanetState,
    QueuedJob,
    QueueKind,
    levels_of,
)
from ogame_bot.planner.formulas.energy import energy_produced
from ogame_bot.planner.protocols import IncomeSource

if TYPE_CHECKING:
    from ogame_bot.domain.account import Account


@dataclass(frozen=True)
class PlanetSpot:
    """Where a planet is and its fixed traits: id, coordinates and params."""

    id: int
    coords: Coords
    params: PlanetParams


class Planet:
    """One planet. Owns its building+shipyard path and the progress through it.

    Levels, stock and the cached queues change only in `refresh()`. Research is not here: it
    belongs to the `Account` and runs from the account's research planet. `account` is needed
    for the research levels and player class that `state()` and `production()` read.
    """

    def __init__(
        self,
        spot: PlanetSpot,
        account: "Account",
        port: GamePort,
        income: IncomeSource,
    ) -> None:
        self.id = spot.id
        self.coords = spot.coords
        self.params = spot.params
        self.account = account
        self.port = port
        self.income = income
        self.buildings: dict[ItemKey, Building] = {}
        self.ships: dict[ItemKey, ShipType] = {}
        self.defenses: dict[ItemKey, DefenseType] = {}
        self.stock = Amounts()
        self.capacity: Amounts | None = None
        self.rate: Amounts | None = None
        self.energy = 0
        self.path: Path | None = None
        self.progress = PathSetProgress()
        self._queued: tuple[QueuedJob, ...] = ()

    def levels(self) -> dict[ItemKey, int]:
        """Levels visible to this planet: account research plus its buildings and units."""
        return levels_of(self.account.account_state(), self.state())

    def queued_jobs(self) -> tuple[QueuedJob, ...]:
        """The jobs cached by the last `refresh()`. The research queue is account-wide, so every
        planet lists it; only the research planet's copy is the account's."""
        return self._queued

    async def refresh(self) -> None:
        """Re-read the queues, then stock, building levels and ship and defense counts.

        The queues go FIRST: a job that finished before the queue read is then reflected in the
        levels read after it, so an idle queue never comes with a level older than its job.
        A tech listed as IN_PROGRESS carries its current level, so it is read like any other.
        """
        await self.refresh_queues()
        await self.refresh_levels()

    async def refresh_queues(self) -> None:
        """Re-read the queues (cached for `busy`) through the port."""
        self._queued = await self.port.queues()

    async def refresh_levels(self) -> None:
        """Re-read stock, building levels and ship and defense counts through the port."""
        resources = await self.port.resources()
        self.stock = Amounts(
            float(resources.metal), float(resources.crystal), float(resources.deuterium)
        )
        self.capacity = _amounts(resources.storage)
        self.rate = _amounts(resources.production)
        self.energy = resources.energy
        ctx = ItemContext(self.account.rules, self.levels, self.port, self.account.player_class)
        record_states(
            self.buildings, await self.port.tech_states(TechCategory.BUILDING), ctx, Building
        )
        record_states(self.ships, await self.port.tech_states(TechCategory.SHIP), ctx, ShipType)
        record_states(
            self.defenses, await self.port.tech_states(TechCategory.DEFENSE), ctx, DefenseType
        )

    def busy(self, queue: QueueKind) -> bool:
        """True if `queue` runs a job on this planet, per the queues cached by `refresh()`."""
        return any(job.queue is queue for job in self._queued)

    def building_item(self) -> ItemKey | None:
        """The item the cached BUILDING queue runs; None when that queue is idle."""
        for job in self._queued:
            if job.queue is QueueKind.BUILDING:
                return job.item
        return None

    def economy(self) -> PlanetEconomy | None:
        """Capacity, income, energy and max temperature as of the last `refresh()`; None until
        the game has reported the storage capacity. An unreported income counts as zero."""
        if self.capacity is None:
            return None
        return PlanetEconomy(
            capacity=self.capacity,
            rate=self.rate if self.rate is not None else Amounts(),
            energy=self.energy,
            max_temperature=self.params.max_temperature,
            energy_produced=energy_produced(
                self.account.rules, self.levels(), self.params.max_temperature
            ),
        )

    def state(self) -> PlanetState:
        """The planner view of this planet as of the last `refresh()`."""
        return PlanetState(
            planet_id=self.id,
            params=self.params,
            buildings={key: b.level for key, b in self.buildings.items()},
            units={
                **{key: s.amount for key, s in self.ships.items()},
                **{key: d.amount for key, d in self.defenses.items()},
            },
            stock=self.stock,
        )

    def production(self) -> Amounts:
        """Income per second at the current levels, from the injected `income` source.

        Not implemented: the projection that needs it is deferred.
        """
        raise NotImplementedError

    def item(self, key: ItemKey) -> Item:
        """The building, ship or defense `key` of this planet; KeyError if it has none."""
        for items in (self.buildings, self.ships, self.defenses):
            if key in items:
                return items[key]
        raise KeyError(f"planet {self.id} has no item {key!r}")


def _amounts(values: PerResource | None) -> Amounts | None:
    if values is None:
        return None
    return Amounts(values.metal, values.crystal, values.deuterium)

"""A planet: its params, its items, its stock and its own building/shipyard path."""

from dataclasses import dataclass
from typing import TYPE_CHECKING

from ogame_bot.domain.items import Building, DefenseType, Item, ShipType
from ogame_bot.domain.ports import GamePort
from ogame_bot.game.contracts import Coords
from ogame_bot.planner.contracts import (
    Amounts,
    ItemKey,
    Path,
    PathSetProgress,
    PlanetParams,
    PlanetState,
    QueueKind,
)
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
        self.path: Path | None = None
        self.progress = PathSetProgress()

    async def refresh(self) -> None:
        """Re-read stock, building levels, ship and defense counts and the queues (cached for
        `busy`) through the port."""
        raise NotImplementedError

    def busy(self, queue: QueueKind) -> bool:
        """True if `queue` runs a job on this planet, per the queues cached by `refresh()`."""
        raise NotImplementedError

    def state(self) -> PlanetState:
        """The planner view of this planet as of the last `refresh()`."""
        raise NotImplementedError

    def production(self) -> Amounts:
        """Income per second at the current levels, from the injected `income` source."""
        raise NotImplementedError

    def item(self, key: ItemKey) -> Item:
        """The building, ship or defense `key` of this planet; KeyError if it has none."""
        raise NotImplementedError

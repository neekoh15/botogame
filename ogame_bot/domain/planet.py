"""A planet: its params, its items, its stock and its own building/shipyard path."""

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
)

if TYPE_CHECKING:
    from ogame_bot.domain.account import Account


class Planet:
    """One planet. Owns its building+shipyard path and the progress through it.

    Levels and stock change only in `refresh()`. Research is not here: it belongs to the
    `Account` and runs from the account's research planet.
    """

    def __init__(
        self,
        planet_id: int,
        coords: Coords,
        params: PlanetParams,
        account: "Account",
        port: GamePort,
    ) -> None:
        self.id = planet_id
        self.coords = coords
        self.params = params
        self.account = account
        self.port = port
        self.buildings: dict[ItemKey, Building] = {}
        self.ships: dict[ItemKey, ShipType] = {}
        self.defenses: dict[ItemKey, DefenseType] = {}
        self.stock = Amounts()
        self.path: Path | None = None
        self.progress = PathSetProgress()

    async def refresh(self) -> None:
        """Re-read stock, building levels, ship and defense counts through the port."""
        raise NotImplementedError

    def state(self) -> PlanetState:
        """The planner view of this planet as of the last `refresh()`."""
        raise NotImplementedError

    def production(self) -> Amounts:
        """Income per second at the current levels (planner formulas)."""
        raise NotImplementedError

    def item(self, key: ItemKey) -> Item:
        """The building, ship or defense `key` of this planet; KeyError if it has none."""
        raise NotImplementedError

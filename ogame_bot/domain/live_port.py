"""`GamePort` over the real game: wraps `game.state` and `game.actions` for one planet."""

from ogame_bot.game.contracts import (
    ActionResult,
    Catalog,
    GameClient,
    Resources,
    TechCategory,
    TechDetails,
    TechState,
)
from ogame_bot.planner.contracts import ItemKey, QueuedJob


class LiveGamePort:
    """Implements `GamePort` for the planet `planet_id` using the injected client and catalog."""

    def __init__(self, client: GameClient, catalog: Catalog, planet_id: int) -> None:
        self.client = client
        self.catalog = catalog
        self.planet_id = planet_id

    async def resources(self) -> Resources:
        raise NotImplementedError

    async def tech_states(self, category: TechCategory) -> list[TechState]:
        raise NotImplementedError

    async def details(self, key: ItemKey) -> TechDetails:
        raise NotImplementedError

    async def queues(self) -> tuple[QueuedJob, ...]:
        """Empty until the queue reader lands."""
        raise NotImplementedError

    async def build_building(self, key: ItemKey) -> ActionResult:
        raise NotImplementedError

    async def research(self, key: ItemKey) -> ActionResult:
        raise NotImplementedError

    async def build_units(self, key: ItemKey, amount: int) -> ActionResult:
        raise NotImplementedError

"""`GamePort` over the real game: wraps `game.state`, `game.actions` and `game.queues` for one
planet."""

import logging
from functools import partial

from ogame_bot.game import actions, queues, state
from ogame_bot.game.contracts import (
    ActionResult,
    Catalog,
    GameClient,
    QueueEntry,
    Resources,
    TechCategory,
    TechDetails,
    TechState,
)
from ogame_bot.game.errors import UnknownTechError
from ogame_bot.planner.contracts import ItemKey, QueuedJob, QueueKind

logger = logging.getLogger(__name__)


class LiveGamePort:
    """Implements `GamePort` for the planet `planet_id` using the injected client and catalog."""

    def __init__(self, client: GameClient, catalog: Catalog, planet_id: int) -> None:
        self.client = client
        self.catalog = catalog
        self.planet_id = planet_id

    async def resources(self) -> Resources:
        return await state.get_resources(self.client, planet_id=self.planet_id)

    async def tech_states(self, category: TechCategory) -> list[TechState]:
        return await state.get_tech_states(
            self.client, self.catalog, category, planet_id=self.planet_id
        )

    async def details(self, key: ItemKey) -> TechDetails:
        tech = self.catalog.resolve(key)
        return await state.get_tech_details(self.client, tech, planet_id=self.planet_id)

    async def queues(self) -> tuple[QueuedJob, ...]:
        """BUILDING, RESEARCH and SHIPYARD jobs of the overview, all under this planet's id."""
        current = await queues.get_queues(self.client, planet_id=self.planet_id)
        slots = (
            (QueueKind.BUILDING, current.building),
            (QueueKind.RESEARCH, current.research),
            (QueueKind.SHIPYARD, current.shipyard),
        )
        jobs = (self._job(kind, entry) for kind, entry in slots if entry is not None)
        return tuple(job for job in jobs if job is not None)

    async def build_building(self, key: ItemKey) -> ActionResult:
        return await actions.build_building(
            self.client, self.catalog, key, planet_id=self.planet_id
        )

    async def research(self, key: ItemKey) -> ActionResult:
        return await actions.research(self.client, self.catalog, key, planet_id=self.planet_id)

    async def build_units(self, key: ItemKey, amount: int) -> ActionResult:
        """Queue `amount` ships or defenses; ValueError if `key` is neither."""
        build = {TechCategory.SHIP: actions.build_ship, TechCategory.DEFENSE: actions.build_defense}
        category = self.catalog.resolve(key).category
        if category not in build:
            raise ValueError(f"{key} is a {category.value}, not a ship or defense")
        reader = partial(state.get_tech_details, self.client)
        return await build[category](
            self.client, self.catalog, reader, key, amount, planet_id=self.planet_id
        )

    def _job(self, kind: QueueKind, entry: QueueEntry) -> QueuedJob | None:
        try:
            item = self.catalog.resolve(entry.tech_id).key
        except UnknownTechError:
            logger.warning("skipping %s queue entry: unknown tech id %s", kind, entry.tech_id)
            return None
        return QueuedJob(kind, self.planet_id, item, entry.level_or_amount, entry.seconds_left)

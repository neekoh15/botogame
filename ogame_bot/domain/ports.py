"""The boundary between the domain objects and the game: one async port per planet.

Domain objects never touch the client; they receive a `GamePort` through their `ItemContext`.
`LiveGamePort` implements it over the real game; tests use a fake.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Protocol

from ogame_bot.game.contracts import ActionResult, Resources, TechCategory, TechDetails, TechState
from ogame_bot.planner.contracts import GameRules, ItemKey, PlayerClass, QueuedJob


class GamePort(Protocol):
    """What the domain needs from the game, bound to ONE planet (the one the calls act on).

    Reads never change the game; the three actions return the game's `ActionResult`. A game
    refusal surfaces as the game layer's `GameActionError`; a clamped-to-zero unit order comes
    back as a not-ok result.
    """

    async def resources(self) -> Resources:
        """Current stock and energy of the planet."""
        ...

    async def tech_states(self, category: TechCategory) -> list[TechState]:
        """Levels (buildings, research) or counts (ships, defenses) listed for `category`."""
        ...

    async def details(self, key: ItemKey) -> TechDetails:
        """Cost of the next level / one unit and `max_buildable` of the item `key`."""
        ...

    async def queues(self) -> tuple[QueuedJob, ...]:
        """Jobs the game is running on this planet: BUILDING, RESEARCH and SHIPYARD entries, each
        with `planet_id` = the planet this port is bound to (the research queue is account-wide,
        so every planet's port lists it). `finishes_in` is the seconds left."""
        ...

    async def build_building(self, key: ItemKey) -> ActionResult:
        """Queue the next level of building `key` on the planet."""
        ...

    async def research(self, key: ItemKey) -> ActionResult:
        """Queue the next level of research `key`, paid at the planet this port is bound to."""
        ...

    async def build_units(self, key: ItemKey, amount: int) -> ActionResult:
        """Queue `amount` ships or defenses `key` (the game clamps to what is affordable)."""
        ...


LevelsProvider = Callable[[], Mapping[ItemKey, int]]
"""Returns the levels visible to an item: account research plus its planet's buildings/units."""


@dataclass(frozen=True)
class ItemContext:
    """What every item object needs: the static rules, the current levels and its port.

    `levels` is called on demand, so items always see the levels of the last `refresh()`.
    `player_class` feeds the duration formulas (the Discoverer researches faster).
    """

    rules: GameRules
    levels: LevelsProvider
    port: GamePort
    player_class: PlayerClass = PlayerClass.GENERAL

"""Item objects: one per catalog entry a planet or the account owns.

    Item (abstract)
      LeveledItem  (level)   -> Building, Research
      UnitItem     (amount)  -> ShipType, DefenseType

Levels and amounts change only when observed (`observe()` or a refresh), never optimistically
after an action. Costs and durations come from the planner formulas fed with `ctx.rules` and
`ctx.levels()`.

Not covered yet: lifeform buildings/research need their own port methods, and expeditions will
use a separate `FleetPort` Protocol, not `GamePort`.
"""

import logging
from abc import ABC, abstractmethod
from collections.abc import Iterable
from typing import TypeVar

from ogame_bot.domain.ports import ItemContext
from ogame_bot.game.contracts import ActionResult, Tech, TechState
from ogame_bot.planner.contracts import Amounts, ItemKey, ItemSpec
from ogame_bot.planner.formulas.costs import cost_at, units_cost
from ogame_bot.planner.formulas.durations import DurationContext, duration_seconds
from ogame_bot.planner.formulas.requirements import missing_requirements

logger = logging.getLogger(__name__)


class Item(ABC):
    """An item of the catalog bound to its rules, its levels and its port."""

    def __init__(self, key: ItemKey, tech: Tech, spec: ItemSpec, ctx: ItemContext) -> None:
        self.key = key
        self.tech = tech
        self.spec = spec
        self.ctx = ctx

    def requirements_met(self) -> bool:
        """True if every level in `spec.requires` is reached in `ctx.levels()`."""
        return not self.missing_requirements()

    def missing_requirements(self) -> dict[ItemKey, int]:
        """Required items below their required level, as key -> required level."""
        return missing_requirements(self.ctx.rules, self.key, self.ctx.levels())

    def next_cost(self) -> Amounts:
        """Cost of the next level (leveled item) or of one unit (unit item)."""
        return self.cost(self._next_n())

    def next_duration(self) -> float:
        """Seconds the next level (or one unit) takes at the current levels."""
        return self.duration(self._next_n())

    def duration(self, n: int) -> float:
        """Seconds of `n`; the meaning of `n` depends on the subclass."""
        context = DurationContext(self.ctx.levels(), self.ctx.player_class)
        return duration_seconds(self.ctx.rules, self.key, n, context)

    async def observe(self) -> None:
        """Read this item's current level or amount from the port and store it."""
        for state in await self.ctx.port.tech_states(self.tech.category):
            if state.tech.id == self.tech.id:
                self.record(state.level_or_amount)
                return
        raise LookupError(f"{self.key} is not listed under {self.tech.category.value}")

    @abstractmethod
    def record(self, value: int) -> None:
        """Store an observed level or amount."""

    @abstractmethod
    def cost(self, n: int) -> Amounts:
        """Cost of `n`; the meaning of `n` depends on the subclass."""

    @abstractmethod
    def _next_n(self) -> int:
        """The `n` of the next level (leveled item) or of one unit (unit item)."""


class LeveledItem(Item):
    """An item with a level: queued one level at a time."""

    level: int = 0

    def cost(self, n: int) -> Amounts:
        """Cost of reaching level `n` (from `n - 1`)."""
        return cost_at(self.spec, n)

    def record(self, value: int) -> None:
        """Store the observed level."""
        self.level = value

    def _next_n(self) -> int:
        return self.level + 1

    @abstractmethod
    async def upgrade(self) -> ActionResult:
        """Queue the next level through the port. Does not change `level`; call `observe()`."""


class Building(LeveledItem):
    """A planet building (supplies, facilities)."""

    async def upgrade(self) -> ActionResult:
        """Queue the next level through `port.build_building`."""
        return await self.ctx.port.build_building(self.key)


class Research(LeveledItem):
    """An account research; its context carries the research planet's port."""

    async def upgrade(self) -> ActionResult:
        """Queue the next level through `port.research`."""
        return await self.ctx.port.research(self.key)


class UnitItem(Item):
    """An item with a count: built in batches."""

    amount: int = 0

    def cost(self, n: int) -> Amounts:
        """Cost of `n` units."""
        return units_cost(self.spec, n)

    def record(self, value: int) -> None:
        """Store the observed count."""
        self.amount = value

    def _next_n(self) -> int:
        return 1

    async def build(self, n: int) -> ActionResult:
        """Queue `n` units through the port. Does not change `amount`; call `observe()`."""
        return await self.ctx.port.build_units(self.key, n)


class ShipType(UnitItem):
    """A ship type built at the shipyard."""


class DefenseType(UnitItem):
    """A defense type built at the shipyard."""


_Observed = TypeVar("_Observed", bound=Item)


def record_states(
    items: dict[ItemKey, _Observed],
    states: Iterable[TechState],
    ctx: ItemContext,
    kind: type[_Observed],
) -> None:
    """Store each listed state in `items`, creating the `kind` item the first time it shows up.

    Techs the rules do not know (no spec to price them) are not tracked: skipped, logged at debug.
    """
    for state in states:
        key = state.tech.key
        if key not in ctx.rules.items:
            logger.debug("skipping %s: not in the rules", key)
            continue
        if key not in items:
            items[key] = kind(key, state.tech, ctx.rules.spec(key), ctx)
        items[key].record(state.level_or_amount)

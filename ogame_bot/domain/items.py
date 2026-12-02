"""Item objects: one per catalog entry a planet or the account owns.

    Item (abstract)
      LeveledItem  (level)   -> Building, Research
      UnitItem     (amount)  -> ShipType, DefenseType

Levels and amounts change only in `observe()` (never optimistically after an action). Costs and
durations come from the planner formulas fed with `ctx.rules` and `ctx.levels()`.

Not covered yet: lifeform buildings/research need their own port methods, and expeditions will
use a separate `FleetPort` Protocol, not `GamePort`.
"""

from abc import ABC, abstractmethod

from ogame_bot.domain.ports import ItemContext
from ogame_bot.game.contracts import ActionResult, Tech
from ogame_bot.planner.contracts import Amounts, ItemKey, ItemSpec


class Item(ABC):
    """An item of the catalog bound to its rules, its levels and its port."""

    def __init__(self, key: ItemKey, tech: Tech, spec: ItemSpec, ctx: ItemContext) -> None:
        self.key = key
        self.tech = tech
        self.spec = spec
        self.ctx = ctx

    def requirements_met(self) -> bool:
        """True if every level in `spec.requires` is reached in `ctx.levels()`."""
        raise NotImplementedError

    def missing_requirements(self) -> dict[ItemKey, int]:
        """Required items below their required level, as key -> required level."""
        raise NotImplementedError

    @abstractmethod
    def next_cost(self) -> Amounts:
        """Cost of the next level (leveled item) or of one unit (unit item)."""

    @abstractmethod
    def next_duration(self) -> float:
        """Seconds the next level (or one unit) takes at the current levels."""

    @abstractmethod
    def cost(self, n: int) -> Amounts:
        """Cost of `n`; the meaning of `n` depends on the subclass."""

    @abstractmethod
    def duration(self, n: int) -> float:
        """Seconds of `n`; the meaning of `n` depends on the subclass."""

    @abstractmethod
    async def observe(self) -> None:
        """Read this item's current level or amount from the port and store it."""


class LeveledItem(Item):
    """An item with a level: queued one level at a time."""

    level: int = 0

    def next_cost(self) -> Amounts:
        """Cost of level `level + 1`."""
        raise NotImplementedError

    def next_duration(self) -> float:
        """Seconds of level `level + 1`."""
        raise NotImplementedError

    def cost(self, n: int) -> Amounts:
        """Cost of reaching level `n` (from `n - 1`)."""
        raise NotImplementedError

    def duration(self, n: int) -> float:
        """Seconds to reach level `n` (from `n - 1`)."""
        raise NotImplementedError

    async def observe(self) -> None:
        """Read the level from the port."""
        raise NotImplementedError

    @abstractmethod
    async def upgrade(self) -> ActionResult:
        """Queue the next level through the port. Does not change `level`; call `observe()`."""


class Building(LeveledItem):
    """A planet building (supplies, facilities)."""

    async def upgrade(self) -> ActionResult:
        """Queue the next level through `port.build_building`."""
        raise NotImplementedError


class Research(LeveledItem):
    """An account research; its context carries the research planet's port."""

    async def upgrade(self) -> ActionResult:
        """Queue the next level through `port.research`."""
        raise NotImplementedError


class UnitItem(Item):
    """An item with a count: built in batches."""

    amount: int = 0

    def next_cost(self) -> Amounts:
        """Cost of one unit."""
        raise NotImplementedError

    def next_duration(self) -> float:
        """Seconds one unit takes."""
        raise NotImplementedError

    def cost(self, n: int) -> Amounts:
        """Cost of `n` units."""
        raise NotImplementedError

    def duration(self, n: int) -> float:
        """Seconds to build `n` units."""
        raise NotImplementedError

    async def observe(self) -> None:
        """Read the count from the port."""
        raise NotImplementedError

    async def build(self, n: int) -> ActionResult:
        """Queue `n` units through the port. Does not change `amount`; call `observe()`."""
        raise NotImplementedError


class ShipType(UnitItem):
    """A ship type built at the shipyard."""


class DefenseType(UnitItem):
    """A defense type built at the shipyard."""

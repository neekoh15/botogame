"""Item objects: one per catalog entry a planet or the account owns.

    Item
      LeveledItem  (level)   -> Building, Research
      UnitItem     (amount)  -> ShipType, DefenseType

Levels and amounts change only in `observe()` (never optimistically after an action). Costs and
durations come from the planner formulas fed with `ctx.rules` and `ctx.levels()`.
"""

from ogame_bot.domain.ports import ItemContext
from ogame_bot.game.contracts import ActionResult, Tech
from ogame_bot.planner.contracts import Amounts, ItemKey, ItemSpec


class Item:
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

    def next_cost(self) -> Amounts:
        """Cost of the next level (leveled item) or of one unit (unit item)."""
        raise NotImplementedError

    def next_duration(self) -> float:
        """Seconds the next level (or one unit) takes at the current levels."""
        raise NotImplementedError

    def cost(self, n: int) -> Amounts:
        """Cost of level `n` (leveled item) or of `n` units (unit item)."""
        raise NotImplementedError

    def duration(self, n: int) -> float:
        """Seconds of level `n` (leveled item) or of `n` units (unit item)."""
        raise NotImplementedError

    async def observe(self) -> None:
        """Read this item's current level or amount from the port and store it."""
        raise NotImplementedError


class LeveledItem(Item):
    """An item with a level: queued one level at a time."""

    level: int = 0

    async def upgrade(self) -> ActionResult:
        """Queue the next level through the port. Does not change `level`; call `observe()`."""
        raise NotImplementedError


class Building(LeveledItem):
    """A planet building (supplies, facilities); upgraded through `port.build_building`."""


class Research(LeveledItem):
    """An account research; upgraded through `port.research` at the research planet."""


class UnitItem(Item):
    """An item with a count: built in batches."""

    amount: int = 0

    async def build(self, n: int) -> ActionResult:
        """Queue `n` units through the port. Does not change `amount`; call `observe()`."""
        raise NotImplementedError


class ShipType(UnitItem):
    """A ship type built at the shipyard."""


class DefenseType(UnitItem):
    """A defense type built at the shipyard."""

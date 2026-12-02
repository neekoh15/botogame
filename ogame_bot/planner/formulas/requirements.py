"""Technology requirements: what an item needs and whether the requirement graph is sane."""

from collections.abc import Mapping

from ogame_bot.planner.specs import GameRules, ItemKey


def missing_requirements(
    rules: GameRules, item: ItemKey, levels: Mapping[ItemKey, int]
) -> dict[ItemKey, int]:
    """Requirements of `item` not met by `levels`: required key -> minimum level needed.

    Only the item's direct `ItemSpec.requires` are checked (a prerequisite's own prerequisites
    are not expanded). `levels` is the merged map of `levels_of` / `Snapshot.levels_for`; an
    absent key counts as level 0. Empty dict when everything is met. UnknownItemError when
    `item` is not in the rules.
    """
    raise NotImplementedError


def check_acyclic(rules: GameRules) -> None:
    """Raise RequirementCycleError if the `requires` of the items form a cycle (an item that,
    through other items, needs itself). A `requires` key unknown to the rules raises
    UnknownItemError."""
    raise NotImplementedError

"""Technology requirements: what an item needs and whether the requirement graph is sane."""

from collections.abc import Mapping

from ogame_bot.planner.errors import RequirementCycleError, UnknownItemError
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
    required = rules.spec(item).requires
    return {key: need for key, need in required.items() if levels.get(key, 0) < need}


def check_acyclic(rules: GameRules) -> None:
    """Raise RequirementCycleError if the `requires` of the items form a cycle (an item that,
    through other items, needs itself). A `requires` key unknown to the rules raises
    UnknownItemError."""
    for spec in rules.items.values():
        for key in spec.requires:
            if key not in rules.items:
                raise UnknownItemError(f"{spec.key} requires unknown item {key!r}")
    finished: set[ItemKey] = set()
    for start in rules.items:
        _visit(rules, start, [], finished)


def _visit(rules: GameRules, key: ItemKey, stack: list[ItemKey], finished: set[ItemKey]) -> None:
    """Depth-first walk of `requires`; `stack` is the chain being explored."""
    if key in finished:
        return
    if key in stack:
        cycle = " -> ".join([*stack[stack.index(key) :], key])
        raise RequirementCycleError(f"requirement cycle: {cycle}")
    stack.append(key)
    for needed in rules.items[key].requires:
        _visit(rules, needed, stack, finished)
    stack.pop()
    finished.add(key)

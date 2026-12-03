"""The queue heads that did not start, described for the status line.

Pure: built from the planner's `blocked_heads`, so the head logic stays in the planner.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field

from ogame_bot.planner.contracts import (
    Amounts,
    GameRules,
    ItemKey,
    Job,
    PathSet,
    PathSetProgress,
    QueueKind,
    WaitReason,
)
from ogame_bot.planner.dispatch import WorldView, blocked_heads, view_after_start
from ogame_bot.planner.dispatch_heads import levels_for
from ogame_bot.planner.formulas.requirements import missing_requirements


@dataclass(frozen=True)
class HeadWait:
    """A queue head that did not start after the tick.

    `level` is the level it would reach (the units still to build for a shipyard step), `cost`
    what that costs (None when it cannot be priced), `stock` what the paying planet has left, and
    `requirements` the unmet requirement keys with the level they need (only for REQUIREMENTS).
    """

    planet_id: int
    queue: QueueKind
    item: ItemKey
    level: int
    wait: WaitReason
    cost: Amounts | None = None
    stock: Amounts = field(default_factory=Amounts)
    requirements: dict[ItemKey, int] = field(default_factory=dict)


def describe_blocked(
    rules: GameRules,
    paths: PathSet,
    progress: PathSetProgress,
    view: WorldView,
    accepted: Sequence[Job],
) -> tuple[HeadWait, ...]:
    """The blocked heads after the tick: `view` is the one `next_jobs` ran on, `accepted` the
    jobs the game took."""
    for job in accepted:
        view = view_after_start(view, job, paths.step(job.ref).queue)
    blocked = blocked_heads(rules, paths, progress, view, frozenset(job.ref for job in accepted))
    waits: list[HeadWait] = []
    for head in blocked:
        step = paths.step(head.ref)
        levels = levels_for(view, head.planet_id)
        if step.queue is QueueKind.SHIPYARD:
            level = step.target - progress.units_built.get(head.ref, 0)
        else:
            level = min(levels.get(step.item, 0) + 1, step.target)
        missing = {}
        if head.wait is WaitReason.REQUIREMENTS and step.item in rules.items:
            missing = missing_requirements(rules, step.item, levels)
        stock = view.planets[head.planet_id].stock
        waits.append(
            HeadWait(
                head.planet_id, step.queue, step.item, level, head.wait, head.cost, stock, missing
            )
        )
    return tuple(waits)

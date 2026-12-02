"""Evaluating one queue head: does it start now, and if not, why."""

from dataclasses import dataclass

from ogame_bot.planner.dispatch_heads import Head, levels_for
from ogame_bot.planner.dispatch_types import BlockedHead, WorldView
from ogame_bot.planner.formulas.costs import cost_at, units_cost
from ogame_bot.planner.formulas.durations import DurationContext, duration_seconds
from ogame_bot.planner.formulas.requirements import missing_requirements
from ogame_bot.planner.paths import PathSetProgress
from ogame_bot.planner.specs import GameRules, ItemKey, ItemSpec
from ogame_bot.planner.states import COVERS_EPSILON, Amounts, QueueKind
from ogame_bot.planner.timeline import Job, WaitReason

UNBOUNDED_UNITS = 1_000_000_000
"""Affordable units of a free item; the step's remaining units cap it."""


@dataclass(frozen=True)
class _Quote:
    """What the head would run now: the level (or batch size) and its total cost."""

    amount: int
    cost: Amounts


def evaluate(
    rules: GameRules, progress: PathSetProgress, view: WorldView, head: Head
) -> Job | BlockedHead:
    """The job the head starts now, or the `BlockedHead` saying what holds it back."""
    levels = levels_for(view, head.planet_id)
    stock = view.planets[head.planet_id].stock
    spec = rules.items.get(head.step.item)
    quote = _quote(spec, head, levels, stock) if spec is not None else None
    wait = _wait_reason(rules, progress, view, head, levels, quote)
    if wait is not None or quote is None:
        cost = quote.cost if quote else None
        return BlockedHead(head.ref, head.planet_id, wait or WaitReason.REQUIREMENTS, cost)
    context = DurationContext(levels, view.player_class)
    duration = duration_seconds(rules, head.step.item, quote.amount, context)
    return Job(
        head.ref, head.index, head.step.item, head.planet_id, quote.amount, quote.cost, duration
    )


def _quote(spec: ItemSpec, head: Head, levels: dict[ItemKey, int], stock: Amounts) -> _Quote:
    if head.step.queue is not QueueKind.SHIPYARD:
        level = levels.get(head.step.item, 0) + 1
        return _Quote(level, cost_at(spec, level))
    remaining = head.step.target - head.units_built
    batch = max(1, min(remaining, _affordable_units(units_cost(spec, 1), stock)))
    return _Quote(batch, units_cost(spec, batch))


def _affordable_units(unit: Amounts, stock: Amounts) -> int:
    """How many units the stock pays for; unbounded when the unit is free."""
    counts = [
        int((have + COVERS_EPSILON) // price)
        for have, price in (
            (stock.metal, unit.metal),
            (stock.crystal, unit.crystal),
            (stock.deuterium, unit.deuterium),
        )
        if price > 0
    ]
    return min(counts, default=UNBOUNDED_UNITS)


def _wait_reason(
    rules: GameRules,
    progress: PathSetProgress,
    view: WorldView,
    head: Head,
    levels: dict[ItemKey, int],
    quote: _Quote | None,
) -> WaitReason | None:
    """First reason, by priority, that the head cannot start; None when it can."""
    if _queue_busy(view, head):
        return WaitReason.QUEUE
    if not all(ref in progress.done for ref in head.step.after):
        return WaitReason.DEPENDENCY
    if quote is None or missing_requirements(rules, head.step.item, levels):
        return WaitReason.REQUIREMENTS
    if _conflicts(rules, view, head):
        return WaitReason.CONFLICT
    if not view.planets[head.planet_id].stock.covers(quote.cost):
        return WaitReason.RESOURCES
    return None


def _queue_busy(view: WorldView, head: Head) -> bool:
    if head.step.queue is QueueKind.RESEARCH:
        return view.research_busy
    return head.step.queue in view.planets[head.planet_id].busy


def _conflicts(rules: GameRules, view: WorldView, head: Head) -> bool:
    """Lab upgrade while research runs; shipyard or nanite upgrade while the shipyard works."""
    consts = rules.constants
    item = head.step.item
    planet = view.planets[head.planet_id]
    if head.step.queue is QueueKind.SHIPYARD:
        return planet.building_item in (consts.shipyard_key, consts.nanite_key)
    if head.step.queue is not QueueKind.BUILDING:
        return False
    lab_vs_research = (
        item == consts.lab_key and head.planet_id == view.research_planet_id and view.research_busy
    )
    shipyard_busy = QueueKind.SHIPYARD in planet.busy
    return lab_vs_research or (item in (consts.shipyard_key, consts.nanite_key) and shipyard_busy)

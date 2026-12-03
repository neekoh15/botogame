"""Mine steps the economy rule may pull forward: the next pending one of each mine item."""

from collections.abc import Iterator
from dataclasses import dataclass

from ogame_bot.planner.auto.contracts import AutoInputs
from ogame_bot.planner.constants import STORED_RESOURCES
from ogame_bot.planner.dispatch_heads import levels_for
from ogame_bot.planner.formulas.costs import cost_at
from ogame_bot.planner.formulas.energy import energy_use_increase
from ogame_bot.planner.paths import PathStep, StepRef
from ogame_bot.planner.specs import GameRules, ItemSpec
from ogame_bot.planner.states import Amounts, QueueKind


@dataclass(frozen=True)
class MineCandidate:
    """A mine upgrade to pull forward: the path step it comes from (`index` in the path), the
    `level` it builds and what that `cost`s."""

    ref: StepRef
    index: int
    step: PathStep
    level: int
    cost: Amounts


def mine_candidates(
    rules: GameRules, inputs: AutoInputs, planet_id: int, stock: Amounts
) -> Iterator[MineCandidate]:
    """Per mine item of the planet's path, its first unfinished step when that step's `after`
    refs are done, the next level is paid by `stock` and the planet's energy covers it."""
    path = inputs.paths.planets.get(planet_id)
    economy = inputs.economies.get(planet_id)
    if path is None or economy is None:
        return
    levels = levels_for(inputs.view, planet_id)
    seen: set[str] = set()
    for index, step in enumerate(path.steps):
        spec = rules.items.get(step.item)
        if step.queue is not QueueKind.BUILDING or step.item in seen or not _is_mine(spec):
            continue
        ref = StepRef(path.scope, step.id)
        level = levels.get(step.item, 0)
        if ref in inputs.progress.done or level >= step.target:
            continue
        seen.add(step.item)
        if not all(after in inputs.progress.done for after in step.after):
            continue
        cost = cost_at(spec, level + 1)
        if stock.covers(cost) and energy_use_increase(spec, level + 1) <= economy.energy:
            yield MineCandidate(ref, index, step, level + 1, cost)


def _is_mine(spec: ItemSpec | None) -> bool:
    production = spec.production if spec else None
    return production is not None and production.output in STORED_RESOURCES

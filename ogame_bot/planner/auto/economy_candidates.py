"""Mine steps the economy rule may pull forward: the next pending one of each mine item."""

from collections.abc import Callable, Iterator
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
    """The affordable mines of `affordable_mines` that the planet's energy covers."""
    economy = inputs.economies.get(planet_id)
    if economy is None:
        return
    for candidate in affordable_mines(rules, inputs, planet_id, stock):
        if mine_energy_increase(rules, candidate) <= economy.energy:
            yield candidate


def mine_energy_increase(rules: GameRules, candidate: MineCandidate) -> int:
    """Extra energy per hour the mine candidate draws."""
    return energy_use_increase(rules.spec(candidate.step.item), candidate.level)


def affordable_mines(
    rules: GameRules, inputs: AutoInputs, planet_id: int, stock: Amounts
) -> Iterator[MineCandidate]:
    """Per mine item of the planet's path, its first unfinished step when that step's `after`
    refs are done and the next level is paid by `stock` (energy not checked)."""
    yield from _next_steps(rules, inputs, planet_id, stock, _is_mine)


def solar_candidate(
    rules: GameRules, inputs: AutoInputs, planet_id: int, stock: Amounts, max_level: int
) -> MineCandidate | None:
    """The solar plant's first unfinished path step when it is ready and paid by `stock` and
    its next level is no higher than `max_level`."""
    solar = rules.constants.solar_plant_key
    found = _next_steps(
        rules, inputs, planet_id, stock, lambda spec: spec is not None and spec.key == solar
    )
    return next((c for c in found if c.level <= max_level), None)


def _next_steps(
    rules: GameRules,
    inputs: AutoInputs,
    planet_id: int,
    stock: Amounts,
    wanted: Callable[[ItemSpec | None], bool],
) -> Iterator[MineCandidate]:
    path = inputs.paths.planets.get(planet_id)
    if path is None:
        return
    levels = levels_for(inputs.view, planet_id)
    seen: set[str] = set()
    for index, step in enumerate(path.steps):
        spec = rules.items.get(step.item)
        if step.queue is not QueueKind.BUILDING or step.item in seen or not wanted(spec):
            continue
        ref = StepRef(path.scope, step.id)
        level = levels.get(step.item, 0)
        if ref in inputs.progress.done or level >= step.target:
            continue
        seen.add(step.item)
        if not all(after in inputs.progress.done for after in step.after):
            continue
        cost = cost_at(spec, level + 1)
        if stock.covers(cost):
            yield MineCandidate(ref, index, step, level + 1, cost)


def _is_mine(spec: ItemSpec | None) -> bool:
    production = spec.production if spec else None
    return production is not None and production.output in STORED_RESOURCES

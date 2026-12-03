"""AutoStepPlanner: runs the auto rules and inserts their steps into the planet paths."""

from collections.abc import Sequence
from dataclasses import replace

from ogame_bot.planner.auto.contracts import (
    AutoInputs,
    AutoPlan,
    AutoReason,
    AutoRule,
    AutoStep,
    CapReached,
)
from ogame_bot.planner.constants import PLANET_QUEUES
from ogame_bot.planner.dispatch_heads import find_heads
from ogame_bot.planner.paths import Path, PathSet, PathStep
from ogame_bot.planner.specs import ItemKey
from ogame_bot.planner.states import QueueKind


class AutoStepPlanner:
    """Runs each rule and puts the steps they ask for in front of the queue head they serve."""

    def __init__(self, rules: Sequence[AutoRule]) -> None:
        self._rules = tuple(rules)

    def plan(self, inputs: AutoInputs) -> AutoPlan:
        """The paths with the auto steps inserted, the steps kept and the caps reached.

        A building or shipyard step goes right before the first unfinished step of its queue in
        its planet's path, or at the end when that queue is finished. The first rule to ask for
        a (planet, item) wins; a step for a planet without a path is dropped. An economy step is
        dropped when an earlier rule already kept a building step for its planet.
        """
        steps: list[AutoStep] = []
        building: set[int] = set()
        caps: list[CapReached] = []
        seen: set[tuple[int, ItemKey]] = set()
        for rule in self._rules:
            output = rule(inputs)
            caps.extend(output.caps_reached)
            for auto in output.steps:
                key = (auto.planet_id, auto.step.item)
                if self._insertable(auto, inputs.paths) and key not in seen:
                    if _redundant_economy(auto, building):
                        continue
                    seen.add(key)
                    steps.append(auto)
                    if auto.step.queue is QueueKind.BUILDING:
                        building.add(auto.planet_id)
        paths = insert_auto_steps(inputs, steps) if steps else inputs.paths
        return AutoPlan(paths, tuple(steps), tuple(caps))

    @staticmethod
    def _insertable(auto: AutoStep, paths: PathSet) -> bool:
        return auto.planet_id in paths.planets and auto.step.queue in PLANET_QUEUES


def _redundant_economy(auto: AutoStep, building: set[int]) -> bool:
    return auto.reason is AutoReason.ECONOMY_PULL_FORWARD and auto.planet_id in building


def insert_auto_steps(inputs: AutoInputs, steps: Sequence[AutoStep]) -> PathSet:
    """The paths with each step put before the first unfinished step of its queue, or at the end."""
    heads = {
        (head.planet_id, head.step.queue): head.index
        for head in find_heads(inputs.paths, inputs.progress, inputs.view)
        if head.planet_id in inputs.paths.planets and head.step.queue in PLANET_QUEUES
    }
    planets = dict(inputs.paths.planets)
    for planet_id, path in inputs.paths.planets.items():
        mine = [s for s in steps if s.planet_id == planet_id]
        if mine:
            planets[planet_id] = _insert_into(path, planet_id, mine, heads)
    return replace(inputs.paths, planets=planets)


def _insert_into(
    path: Path, planet_id: int, steps: list[AutoStep], heads: dict[tuple[int, QueueKind], int]
) -> Path:
    taken = {step.id for step in path.steps}
    before: dict[int, list[PathStep]] = {}
    for auto in steps:
        if auto.step.id in taken:
            continue
        taken.add(auto.step.id)
        index = heads.get((planet_id, auto.step.queue), len(path.steps))
        before.setdefault(index, []).append(auto.step)
    merged: list[PathStep] = []
    for index, step in enumerate(path.steps):
        merged.extend(before.get(index, ()))
        merged.append(step)
    merged.extend(before.get(len(path.steps), ()))
    return replace(path, steps=tuple(merged))

"""AutoStepPlanner: where auto steps land in the paths, with fake rules."""

from ogame_bot.planner.auto.contracts import (
    AutoConfig,
    AutoInputs,
    AutoReason,
    AutoStep,
    CapReached,
    RuleOutput,
)
from ogame_bot.planner.auto.extend import AutoStepPlanner
from ogame_bot.planner.dispatch_types import PlanetView, WorldView
from ogame_bot.planner.paths import Path, PathSet, PathSetProgress, PathStep, StepRef, auto_step_id
from ogame_bot.planner.specs import PlayerClass
from ogame_bot.planner.states import Amounts, QueueKind

B, S = QueueKind.BUILDING, QueueKind.SHIPYARD


def _inputs(planet_steps, planets=(1,), done=()) -> AutoInputs:
    paths = PathSet(
        Path("research", 1),
        {pid: Path(f"planet-{pid}", 1, tuple(planet_steps)) for pid in planets},
    )
    progress = PathSetProgress(done=frozenset(StepRef("planet-1", d) for d in done))
    view = WorldView(
        {},
        {pid: PlanetView({}, Amounts()) for pid in planets},
        False,
        1,
        PlayerClass.GENERAL,
    )
    return AutoInputs(AutoConfig(), paths, progress, view, (), {})


def _auto(item, target, queue=B, planet_id=1) -> AutoStep:
    step = PathStep(auto_step_id(item, target), item, queue, target)
    return AutoStep(planet_id, step, AutoReason.STORAGE_FILLING)


def _rule(*steps, caps=()):
    return lambda inputs: RuleOutput(tuple(steps), tuple(caps))


def _ids(plan, planet_id=1):
    return [s.id for s in plan.paths.planets[planet_id].steps]


def test_building_step_goes_before_the_building_head():
    inputs = _inputs([PathStep("a", "mine", B, 2), PathStep("b", "mine", B, 3)], done=["a"])
    plan = AutoStepPlanner([_rule(_auto("store", 2))]).plan(inputs)
    assert _ids(plan) == ["a", "auto.store.2", "b"]


def test_shipyard_step_goes_before_shipyard_head_not_building_head():
    steps = [PathStep("b", "mine", B, 3), PathStep("y", "ship", S, 5)]
    plan = AutoStepPlanner([_rule(_auto("sat", 3, S))]).plan(_inputs(steps))
    assert _ids(plan) == ["b", "auto.sat.3", "y"]


def test_finished_queue_appends():
    inputs = _inputs([PathStep("a", "mine", B, 2)], done=["a"])
    plan = AutoStepPlanner([_rule(_auto("store", 2))]).plan(inputs)
    assert _ids(plan) == ["a", "auto.store.2"]


def test_same_planet_item_keeps_first_rule():
    first, second = _auto("store", 2), _auto("store", 3)
    plan = AutoStepPlanner([_rule(first), _rule(second)]).plan(_inputs([PathStep("a", "m", B, 2)]))
    assert plan.steps == (first,)
    assert _ids(plan) == ["auto.store.2", "a"]


def test_planet_without_path_is_dropped():
    plan = AutoStepPlanner([_rule(_auto("store", 2, planet_id=9))]).plan(
        _inputs([PathStep("a", "m", B, 2)])
    )
    assert plan.steps == ()
    assert _ids(plan) == ["a"]


def test_no_rules_leaves_paths_unchanged_and_caps_are_collected():
    inputs = _inputs([PathStep("a", "m", B, 2)])
    assert AutoStepPlanner([]).plan(inputs).paths is inputs.paths
    cap = CapReached(1, B, "store", 5, 4, None, None)
    plan = AutoStepPlanner([_rule(caps=[cap]), _rule(caps=[cap])]).plan(inputs)
    assert cap in plan.caps_reached
    assert plan.paths is inputs.paths


def test_other_planets_are_untouched():
    inputs = _inputs([PathStep("a", "m", B, 2)], planets=(1, 2))
    plan = AutoStepPlanner([_rule(_auto("store", 2, planet_id=2))]).plan(inputs)
    assert _ids(plan, 1) == ["a"]
    assert _ids(plan, 2) == ["auto.store.2", "a"]


def _economy(item, target, planet_id=1) -> AutoStep:
    step = PathStep(auto_step_id(item, target), item, B, target)
    return AutoStep(planet_id, step, AutoReason.ECONOMY_PULL_FORWARD)


def test_economy_step_dropped_when_earlier_rule_kept_a_building_step():
    steps = [PathStep("a", "mine", B, 2)]
    plan = AutoStepPlanner([_rule(_auto("store", 2)), _rule(_economy("mine", 3))]).plan(
        _inputs(steps)
    )
    assert _ids(plan) == ["auto.store.2", "a"]


def test_economy_step_kept_without_building_step_or_for_other_planet():
    steps = [PathStep("a", "mine", B, 2)]
    alone = AutoStepPlanner([_rule(_economy("mine", 3))]).plan(_inputs(steps))
    assert _ids(alone) == ["auto.mine.3", "a"]
    other = AutoStepPlanner([_rule(_auto("store", 2, planet_id=2)), _rule(_economy("mine", 3))])
    assert len(other.plan(_inputs(steps, planets=(1, 2))).steps) == 2


def test_economy_step_kept_after_shipyard_step():
    plan = AutoStepPlanner([_rule(_auto("sat", 3, S)), _rule(_economy("mine", 3))]).plan(
        _inputs([PathStep("a", "mine", B, 2)])
    )
    assert len(plan.steps) == 2

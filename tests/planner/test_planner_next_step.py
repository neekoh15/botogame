"""pending_steps: the step each queue starts next, on small inline rules."""

from ogame_bot.game.models import Cost, TechCategory
from ogame_bot.planner.dispatch_types import PlanetView, WorldView
from ogame_bot.planner.next_step import PlanWorld, pending_steps
from ogame_bot.planner.paths import Path, PathSet, PathSetProgress, PathStep, StepRef
from ogame_bot.planner.specs import (
    FormulaConstants,
    GameRules,
    ItemSpec,
    PlayerClass,
    UniverseParams,
)
from ogame_bot.planner.states import Amounts, QueuedJob, QueueKind

B, R = QueueKind.BUILDING, QueueKind.RESEARCH


def _rules() -> GameRules:
    items = {
        "mine": ItemSpec("mine", TechCategory.BUILDING, Cost(100, 0), factor=2.0),
        "other": ItemSpec("other", TechCategory.BUILDING, Cost(70, 0)),
        "tech": ItemSpec("tech", TechCategory.RESEARCH, Cost(10, 5), factor=2.0),
    }
    return GameRules(FormulaConstants(), UniverseParams(), items)


def _paths(research=(), buildings=()) -> PathSet:
    return PathSet(Path("research", 1, tuple(research)), {1: Path("planet-1", 1, tuple(buildings))})


def _view(levels=None, research=None) -> WorldView:
    planet = PlanetView(levels or {}, Amounts())
    return WorldView(research or {}, {1: planet}, False, 1, PlayerClass.GENERAL)


def _step(sid, item, queue, target):
    return PathStep(sid, item, queue, target)


def _pending(paths, view, queued=(), progress=None):
    world = PlanWorld(paths, progress or PathSetProgress(), view, tuple(queued))
    return pending_steps(_rules(), world)


def test_idle_queue_starts_its_head():
    paths = _paths(buildings=[_step("a", "mine", B, 3)])
    (step,) = _pending(paths, _view({"mine": 1}))
    assert step.ref == StepRef("planet-1", "a")
    assert (step.index, step.planet_id, step.level) == (0, 1, 2)
    assert step.cost == Amounts(200, 0)
    assert step.queue_free_in == 0


def test_running_job_that_reaches_the_target_moves_to_the_step_after():
    paths = _paths(buildings=[_step("a", "mine", B, 2), _step("b", "other", B, 1)])
    job = QueuedJob(B, 1, "mine", 2, 120.0)
    (step,) = _pending(paths, _view({"mine": 1}), [job])
    assert step.ref == StepRef("planet-1", "b")
    assert step.index == 1
    assert step.cost == Amounts(70, 0)
    assert step.queue_free_in == 120.0


def test_running_job_below_the_target_keeps_the_head():
    paths = _paths(buildings=[_step("a", "mine", B, 4)])
    job = QueuedJob(B, 1, "mine", 2, 50.0)
    (step,) = _pending(paths, _view({"mine": 1}), [job])
    assert step.ref == StepRef("planet-1", "a")
    assert step.level == 3
    assert step.queue_free_in == 50.0


def test_finished_path_has_none():
    paths = _paths(buildings=[_step("a", "mine", B, 2)])
    job = QueuedJob(B, 1, "mine", 2, 10.0)
    assert _pending(paths, _view({"mine": 1}), [job]) == ()
    assert _pending(paths, _view({"mine": 2})) == ()


def test_done_steps_are_skipped():
    paths = _paths(buildings=[_step("a", "mine", B, 2), _step("b", "other", B, 1)])
    progress = PathSetProgress(done=frozenset({StepRef("planet-1", "b")}))
    job = QueuedJob(B, 1, "mine", 2, 10.0)
    assert _pending(paths, _view({"mine": 1}), [job], progress) == ()


def test_research_and_building_queues_are_independent():
    paths = _paths(research=[_step("t", "tech", R, 1)], buildings=[_step("a", "mine", B, 2)])
    job = QueuedJob(R, 1, "tech", 1, 30.0)
    by_queue = {s.step.queue: s for s in _pending(paths, _view({"mine": 1}), [job])}
    assert set(by_queue) == {B}
    assert by_queue[B].queue_free_in == 0


def test_job_on_another_planet_does_not_count():
    paths = _paths(buildings=[_step("a", "mine", B, 2)])
    job = QueuedJob(B, 2, "mine", 2, 30.0)
    (step,) = _pending(paths, _view({"mine": 1}), [job])
    assert step.ref == StepRef("planet-1", "a")
    assert step.queue_free_in == 0

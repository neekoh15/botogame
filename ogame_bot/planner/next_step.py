"""The step each queue will start next, which is what the paths still have to pay."""

from dataclasses import dataclass

from ogame_bot.planner.dispatch_heads import Head, find_heads, levels_for
from ogame_bot.planner.dispatch_types import WorldView
from ogame_bot.planner.formulas.costs import cost_at
from ogame_bot.planner.paths import PathSet, PathSetProgress, PathStep, StepRef
from ogame_bot.planner.specs import GameRules
from ogame_bot.planner.states import Amounts, QueuedJob, QueueKind

_PRICED_QUEUES = (QueueKind.RESEARCH, QueueKind.BUILDING)


@dataclass(frozen=True)
class PendingStep:
    """The step a queue starts next. `planet_id` is the planet that runs and pays it (the
    research planet for research); `level` is the level it builds to and `cost` what that costs;
    `queue_free_in` is the seconds until the queue is free (0 when idle)."""

    ref: StepRef
    index: int
    step: PathStep
    planet_id: int
    level: int
    cost: Amounts
    queue_free_in: float


@dataclass(frozen=True)
class PlanWorld:
    """The paths, how far they are done, the world now and the jobs already queued."""

    paths: PathSet
    progress: PathSetProgress
    view: WorldView
    queued: tuple[QueuedJob, ...]


def pending_steps(rules: GameRules, world: PlanWorld) -> tuple[PendingStep, ...]:
    """The next step to start of each research and building queue, in head order.

    An idle queue starts its head. While a job runs and reaches the head's target, the queue
    starts the first step after the head that is neither done nor reached by then. A queue whose
    path has nothing left gives none. Shipyard queues are not listed.
    """
    pending: list[PendingStep] = []
    for head in find_heads(world.paths, world.progress, world.view):
        if head.step.queue not in _PRICED_QUEUES:
            continue
        step = _next_to_start(rules, world, head)
        if step is not None:
            pending.append(step)
    return tuple(pending)


def _next_to_start(rules: GameRules, world: PlanWorld, head: Head) -> PendingStep | None:
    queue = head.step.queue
    levels = dict(levels_for(world.view, head.planet_id))
    free_in = 0.0
    for job in world.queued:
        if job.queue is not queue or job.planet_id != head.planet_id:
            continue
        free_in = max(free_in, job.finishes_in)
        if job.item == head.step.item:
            levels[job.item] = job.level_or_amount
    paths = world.paths
    path = paths.research if queue is QueueKind.RESEARCH else paths.planets[head.planet_id]
    for index in range(head.index, len(path.steps)):
        step = path.steps[index]
        ref = StepRef(path.scope, step.id)
        level = levels.get(step.item, 0)
        if step.queue is queue and ref not in world.progress.done and level < step.target:
            cost = cost_at(rules.spec(step.item), level + 1)
            return PendingStep(ref, index, step, head.planet_id, level + 1, cost, free_in)
    return None

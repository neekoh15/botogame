"""Dispatch: which queue heads start right now. Pure; the projector and the live runner share it."""

from dataclasses import replace

from ogame_bot.planner.dispatch_eval import evaluate
from ogame_bot.planner.dispatch_heads import find_heads
from ogame_bot.planner.dispatch_types import BlockedHead, PlanetView, WorldView
from ogame_bot.planner.paths import PathSet, PathSetProgress, StepRef
from ogame_bot.planner.specs import GameRules
from ogame_bot.planner.states import QueueKind
from ogame_bot.planner.timeline import Job

__all__ = [
    "BlockedHead",
    "PlanetView",
    "WorldView",
    "blocked_heads",
    "next_jobs",
    "view_after_start",
]


def next_jobs(
    rules: GameRules, paths: PathSet, progress: PathSetProgress, view: WorldView
) -> tuple[Job, ...]:
    """Jobs that start NOW, in the order they start.

    Heads: the first unfinished step of the research path, and per planet the first unfinished
    BUILDING step and first unfinished SHIPYARD step. A head starts when its queue is idle, its
    `after` refs are in `progress.done`, its game requirements are met (research steps vs lab
    planet buildings + account research; planet steps vs account research + that planet's
    levels), no conflict applies (lab upgrade on the lab planet while research runs; shipyard
    or nanite upgrade while the shipyard queue runs) and the paying planet can afford it now.
    Startable heads are taken by `view.head_order`, then by planet id; each started job
    deducts its cost before the next head is checked. Surplus never pulls step N+1 of a queue
    before step N. Job routing: a research job has `Job.planet_id = view.research_planet_id`
    and is paid from that planet's stock; a planet job carries its own planet id. Job
    durations use `DurationContext.levels` = account research plus the lab planet's
    buildings for research steps, and account research plus that planet's levels for planet
    steps. Building/research jobs are one level (the level after the current one,
    capped by the step target); a shipyard job is a batch of min(remaining units, affordable
    now), at least 1, with cost and duration of the whole batch.
    """
    jobs: list[Job] = []
    for head in find_heads(paths, progress, view):
        result = evaluate(rules, progress, view, head)
        if isinstance(result, Job):
            jobs.append(result)
            view = view_after_start(view, result, head.step.queue)
    return tuple(jobs)


def view_after_start(view: WorldView, job: Job, queue: QueueKind) -> WorldView:
    """The view once `job` runs in `queue`: its cost leaves the paying planet's stock and the
    queue is busy. Pass the result of the last started job to `blocked_heads`."""
    planet = view.planets[job.planet_id]
    busy = planet.busy if queue is QueueKind.RESEARCH else planet.busy | {queue}
    building_item = job.item if queue is QueueKind.BUILDING else planet.building_item
    paid = replace(planet, stock=planet.stock - job.cost, busy=busy, building_item=building_item)
    return replace(
        view,
        planets={**view.planets, job.planet_id: paid},
        research_busy=view.research_busy or queue is QueueKind.RESEARCH,
    )


def blocked_heads(
    rules: GameRules,
    paths: PathSet,
    progress: PathSetProgress,
    view: WorldView,
    started: frozenset[StepRef] = frozenset(),
) -> tuple[BlockedHead, ...]:
    """The unfinished queue heads that `next_jobs` did not start, with their `WaitReason`.

    Evaluated AFTER `next_jobs` has deducted the started costs: the `view` passed in must be the
    one `next_jobs` left (stock reduced, started queues marked busy). Reason priority: QUEUE
    (busy), DEPENDENCY (`after` not done), REQUIREMENTS, CONFLICT, RESOURCES. The simulator
    uses it for the wait reasons of later jobs, for the soonest time a RESOURCES head becomes
    affordable (`seconds_to_afford` on its `cost`), and to classify `Timeline.unscheduled`.
    `started` holds the refs of the jobs `next_jobs` started: those heads are running, not
    blocked, so they are left out (progress does not yet mark them done).
    """
    heads = (h for h in find_heads(paths, progress, view) if h.ref not in started)
    results = (evaluate(rules, progress, view, h) for h in heads)
    return tuple(r for r in results if isinstance(r, BlockedHead))

"""The economy world of a planet: its waiting building head and the heads that wait on resources."""

from collections.abc import Mapping
from dataclasses import dataclass

from ogame_bot.planner.auto.contracts import AutoInputs
from ogame_bot.planner.auto.economy_sim import WaitingHead
from ogame_bot.planner.constants import STORED_RESOURCES
from ogame_bot.planner.dispatch import BlockedHead, blocked_heads, next_jobs, view_after_start
from ogame_bot.planner.dispatch_heads import find_heads
from ogame_bot.planner.dispatch_types import WorldView
from ogame_bot.planner.next_step import PlanWorld, pending_steps
from ogame_bot.planner.paths import StepRef
from ogame_bot.planner.specs import GameRules
from ogame_bot.planner.states import Amounts, QueuedJob, QueueKind
from ogame_bot.planner.timeline import Job, WaitReason


@dataclass(frozen=True)
class EconomyWorld:
    """What the economy rule reads of a planet: its `stock` left after this tick's starts, the
    building head waiting for resources and every head waiting on this planet's resources."""

    planet_id: int
    stock: Amounts
    building_head: BlockedHead
    heads: tuple[WaitingHead, ...]


def economy_world(rules: GameRules, inputs: AutoInputs, planet_id: int) -> EconomyWorld | None:
    """The economy world of `planet_id`, or None when there is nothing to pull forward.

    None when the planet's building queue is busy or its head starts now, when that head waits
    for anything but resources, or when a resource a waiting head lacks has no income.
    """
    economy = inputs.economies.get(planet_id)
    if economy is None or planet_id not in inputs.view.planets:
        return None
    queues = _queues(inputs, inputs.view)
    view, jobs = _after_starts(rules, inputs, queues)
    blocked = blocked_heads(
        rules, inputs.paths, inputs.progress, view, frozenset(job.ref for job in jobs)
    )
    building = _building_head(blocked, queues, planet_id)
    if building is None or building.wait is not WaitReason.RESOURCES:
        return None
    heads = [
        WaitingHead(b.ref, b.cost, 0.0)
        for b in blocked
        if b.planet_id == planet_id and b.wait is WaitReason.RESOURCES and b.cost is not None
    ]
    heads.extend(_research_waiting(rules, inputs, view, blocked, _Running(queues, jobs), planet_id))
    stock = view.planets[planet_id].stock
    if any(_lacks_income(h.cost, stock, economy.rate) for h in heads):
        return None
    return EconomyWorld(planet_id, stock, building, tuple(heads))


def _queues(inputs: AutoInputs, view: WorldView) -> Mapping[StepRef, QueueKind]:
    return {h.ref: h.step.queue for h in find_heads(inputs.paths, inputs.progress, view)}


def _after_starts(
    rules: GameRules, inputs: AutoInputs, queues: Mapping[StepRef, QueueKind]
) -> tuple[WorldView, tuple[Job, ...]]:
    """The view once the jobs that start this tick have paid, and those jobs."""
    view = inputs.view
    jobs = next_jobs(rules, inputs.paths, inputs.progress, view)
    for job in jobs:
        view = view_after_start(view, job, queues[job.ref])
    return view, jobs


def _building_head(
    blocked: tuple[BlockedHead, ...], queues: Mapping[StepRef, QueueKind], planet_id: int
) -> BlockedHead | None:
    for head in blocked:
        if head.planet_id == planet_id and queues.get(head.ref) is QueueKind.BUILDING:
            return head
    return None


@dataclass(frozen=True)
class _Running:
    """The queue of every head and the jobs that start this tick."""

    queues: Mapping[StepRef, QueueKind]
    started: tuple[Job, ...]

    def research_started(self, planet_id: int) -> list[Job]:
        return [
            j
            for j in self.started
            if j.planet_id == planet_id and self.queues[j.ref] is QueueKind.RESEARCH
        ]


def _research_waiting(
    rules: GameRules,
    inputs: AutoInputs,
    view: WorldView,
    blocked: tuple[BlockedHead, ...],
    running: _Running,
    planet_id: int,
) -> list[WaitingHead]:
    """The next pending research step while the research queue is busy, when this planet pays.
    A research job that starts this tick counts as running for its duration."""
    queues = running.queues
    starting = running.research_started(planet_id)
    busy = starting or any(
        b.planet_id == planet_id
        and queues.get(b.ref) is QueueKind.RESEARCH
        and b.wait is WaitReason.QUEUE
        for b in blocked
    )
    if not busy:
        return []
    soon = tuple(
        QueuedJob(QueueKind.RESEARCH, j.planet_id, j.item, j.level_or_amount, j.duration)
        for j in starting
    )
    world = PlanWorld(inputs.paths, inputs.progress, view, (*inputs.queued, *soon))
    return [
        WaitingHead(p.ref, p.cost, p.queue_free_in)
        for p in pending_steps(rules, world)
        if p.step.queue is QueueKind.RESEARCH and p.planet_id == planet_id
    ]


def _lacks_income(cost: Amounts, stock: Amounts, rate: Amounts) -> bool:
    """True when `cost` needs more of a resource than the stock has and none comes in."""
    for resource in STORED_RESOURCES:
        name = resource.value
        if getattr(cost, name) > getattr(stock, name) and getattr(rate, name) <= 0:
            return True
    return False

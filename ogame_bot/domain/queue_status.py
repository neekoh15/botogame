"""What each build queue is doing after a tick: running, waiting for resources, or idle otherwise.

Pure: built from the dispatch result (`next_jobs`, `blocked_heads`), so the head logic lives only
in the planner.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from enum import StrEnum

from ogame_bot.planner.contracts import Job, PathSet, PathSetProgress, QueueKind
from ogame_bot.planner.dispatch import WorldView, blocked_heads, view_after_start
from ogame_bot.planner.specs import GameRules
from ogame_bot.planner.timeline import WaitReason


class QueueState(StrEnum):
    """Why a queue is or is not producing right now."""

    BUSY = "busy"
    IDLE_RESOURCES = "idle_resources"  # its next path head exists but is unaffordable
    IDLE_OTHER = "idle_other"  # no head, requirements, conflict or path done


@dataclass(frozen=True)
class QueueStatus:
    """State of one queue. The research queue is account-wide: it carries the research planet."""

    planet_id: int
    queue: QueueKind
    state: QueueState


@dataclass(frozen=True)
class QueueWait:
    """A queue head that did not start, and why."""

    planet_id: int
    queue: QueueKind
    wait: WaitReason


def _state(busy: bool, waiting_resources: bool) -> QueueState:
    if busy:
        return QueueState.BUSY
    return QueueState.IDLE_RESOURCES if waiting_resources else QueueState.IDLE_OTHER


def classify_queues(view: WorldView, waits: Iterable[QueueWait]) -> tuple[QueueStatus, ...]:
    """Every queue of `view` (building and shipyard per planet, research once) with its state.

    `view` must already include the jobs started this tick (see `view_after_start`).
    """
    waiting = {(w.planet_id, w.queue) for w in waits if w.wait is WaitReason.RESOURCES}
    statuses = [
        QueueStatus(planet_id, queue, _state(queue in planet.busy, (planet_id, queue) in waiting))
        for planet_id, planet in view.planets.items()
        for queue in (QueueKind.BUILDING, QueueKind.SHIPYARD)
    ]
    research = view.research_planet_id
    research_waiting = (research, QueueKind.RESEARCH) in waiting
    statuses.append(
        QueueStatus(research, QueueKind.RESEARCH, _state(view.research_busy, research_waiting))
    )
    return tuple(statuses)


def observe_queues(
    rules: GameRules,
    paths: PathSet,
    progress: PathSetProgress,
    view: WorldView,
    accepted: Sequence[Job],
) -> tuple[QueueStatus, ...]:
    """Queue states after the tick: `view` is the one `next_jobs` ran on, `accepted` the jobs
    the game took, `progress` as of now."""
    for job in accepted:
        view = view_after_start(view, job, paths.step(job.ref).queue)
    blocked = blocked_heads(rules, paths, progress, view, frozenset(job.ref for job in accepted))
    waits = [QueueWait(b.planet_id, paths.step(b.ref).queue, b.wait) for b in blocked]
    return classify_queues(view, waits)

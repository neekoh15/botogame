"""The path projector: plays a path set forward in time using the dispatch rules."""

from dataclasses import dataclass

from ogame_bot.planner.paths import PathSet, PathSetProgress
from ogame_bot.planner.protocols import IncomeSource
from ogame_bot.planner.specs import GameRules
from ogame_bot.planner.states import DEFAULT_HEAD_ORDER, QueueKind, Snapshot
from ogame_bot.planner.timeline import Timeline


@dataclass(frozen=True)
class Simulator:
    """Implements `Projector`. Pure and deterministic; never reorders steps.

    `income` gives each planet's resource rate; `head_order` is the order startable queue heads
    are taken in (see `dispatch.next_jobs`).
    """

    rules: GameRules
    income: IncomeSource
    head_order: tuple[QueueKind, ...] = DEFAULT_HEAD_ORDER

    def project(self, paths: PathSet, snapshot: Snapshot, progress: PathSetProgress) -> Timeline:
        """Timeline of the unfinished steps of `paths` starting from `snapshot`.

        Event loop: seed busy queues from `snapshot.queued`; at each event time build a
        `WorldView`, ask `next_jobs` what starts, deduct costs, advance stock with the income
        model (capped by storage), apply finished jobs to the levels, and jump to the next
        event (a job finishing, or the soonest time a blocked head becomes affordable, from
        `dispatch.blocked_heads`). Records `WaitReason` per job. A shipyard job is a batch
        of min(remaining, affordable now) units, at least 1. When a batch completes its
        size is added to `units_built`; the step is done only when the total reaches the
        target, otherwise the next batch is dispatched again. `progress.done` and the
        levels advance as jobs finish. Steps that can never start (deadlock, never affordable) end in
        `Timeline.unscheduled`. `Timeline.taken_at` is `snapshot.taken_at`.
        """
        raise NotImplementedError

"""Dispatch: which queue heads start right now. Pure; the projector and the live runner share it."""

from collections.abc import Mapping
from dataclasses import dataclass, field

from ogame_bot.planner.paths import PathSet, PathSetProgress, StepRef
from ogame_bot.planner.specs import GameRules, ItemKey, PlayerClass
from ogame_bot.planner.states import DEFAULT_HEAD_ORDER, Amounts, QueueKind
from ogame_bot.planner.timeline import Job, WaitReason


@dataclass(frozen=True)
class PlanetView:
    """What dispatch needs of one planet: its building and unit levels (not account research),
    its stock now, and which of its queues (BUILDING, SHIPYARD) are busy."""

    levels: Mapping[ItemKey, int] = field(default_factory=dict)
    stock: Amounts = field(default_factory=Amounts)
    busy: frozenset[QueueKind] = frozenset()


@dataclass(frozen=True)
class WorldView:
    """The world dispatch decides on. `research_levels` are the account's research levels;
    `planets` are keyed by planet id; `research_busy` says the single research queue is running;
    research is paid from the stock of `research_planet_id`."""

    research_levels: Mapping[ItemKey, int]
    planets: Mapping[int, PlanetView]
    research_busy: bool
    research_planet_id: int
    player_class: PlayerClass
    head_order: tuple[QueueKind, ...] = DEFAULT_HEAD_ORDER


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
    raise NotImplementedError


@dataclass(frozen=True)
class BlockedHead:
    """A queue head that did not start and why. `cost` is what it would cost (the whole batch
    for a shipyard step, one unit's cost when nothing is affordable), None when it cannot be
    priced (e.g. unknown item)."""

    ref: StepRef
    planet_id: int
    wait: WaitReason
    cost: Amounts | None = None


def blocked_heads(
    rules: GameRules, paths: PathSet, progress: PathSetProgress, view: WorldView
) -> tuple[BlockedHead, ...]:
    """The unfinished queue heads that `next_jobs` did not start, with their `WaitReason`.

    Evaluated AFTER `next_jobs` has deducted the started costs: the `view` passed in must be the
    one `next_jobs` left (stock reduced, started queues marked busy). Reason priority: QUEUE
    (busy), DEPENDENCY (`after` not done), REQUIREMENTS, CONFLICT, RESOURCES. The simulator
    uses it for the wait reasons of later jobs, for the soonest time a RESOURCES head becomes
    affordable (`seconds_to_afford` on its `cost`), and to classify `Timeline.unscheduled`.
    """
    raise NotImplementedError

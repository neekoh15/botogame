"""Output of a projection and of the path checker: jobs on a timeline and the issues found."""

from dataclasses import dataclass, field
from enum import StrEnum

from ogame_bot.planner.paths import StepRef
from ogame_bot.planner.specs import ItemKey
from ogame_bot.planner.states import Amounts


class WaitReason(StrEnum):
    """Why a job did not start earlier: what held its queue head back."""

    RESOURCES = "resources"  # the paying planet could not afford it yet
    QUEUE = "queue"  # its queue was busy
    REQUIREMENTS = "requirements"  # game requirements not completed
    DEPENDENCY = "dependency"  # an `after` step was not done
    CONFLICT = "conflict"  # lab upgrade vs research, shipyard/nanite vs shipyard job
    NONE = "none"  # started the moment it became the head


@dataclass(frozen=True)
class Job:
    """A concrete order: do `item` to `level_or_amount` on `planet_id`, paid with `cost`.

    `path_index` is the position of the step in its path. `duration` is seconds. Building and
    research jobs are one level each. A shipyard job is a batch: `level_or_amount` is the batch
    size, `cost` and `duration` cover the whole batch. Batch size = min(remaining units of the
    step, units affordable now), at least 1; it never waits for the full step to be affordable.
    """

    ref: StepRef
    path_index: int
    item: ItemKey
    planet_id: int
    level_or_amount: int
    cost: Amounts
    duration: float


@dataclass(frozen=True)
class ScheduledJob:
    """A job placed on the timeline. `start`/`end` are seconds after the snapshot time."""

    job: Job
    start: float
    end: float
    wait: WaitReason = WaitReason.NONE


@dataclass(frozen=True)
class Timeline:
    """A projection: jobs in start order and the steps that could not be scheduled.

    `taken_at` is the snapshot time (epoch seconds) that job times are relative to.
    `unscheduled` pairs each stuck step with what blocked it (deadlock, never affordable).
    """

    taken_at: float = 0.0
    jobs: tuple[ScheduledJob, ...] = ()
    unscheduled: tuple[tuple[StepRef, WaitReason], ...] = ()

    @property
    def makespan(self) -> float:
        """Seconds from the snapshot to the end of the last job (0 for an empty timeline)."""
        return max((j.end for j in self.jobs), default=0.0)


class IssueKind(StrEnum):
    """What a check found."""

    DUPLICATE_ID = "duplicate_id"
    UNKNOWN_ITEM = "unknown_item"
    WRONG_QUEUE = "wrong_queue"  # step queue does not match the item's category
    WRONG_PATH_KIND = "wrong_path_kind"  # e.g. a building step in the research path
    BAD_DEPENDENCY = "bad_dependency"  # `after` points at a later step of the same path
    BAD_REFERENCE = "bad_reference"  # `after` points at a step or path that does not exist
    DEADLOCK = "deadlock"  # cross-path `after` cycle
    NON_MONOTONIC = "non_monotonic"  # a target lower than an earlier target of the same item
    REQUIREMENT_NOT_REACHED = "requirement_not_reached"  # game requirement not met before step
    INFEASIBLE = "infeasible"  # the projection could not schedule the step
    ALREADY_DONE = "already_done"  # the snapshot already satisfies the target


class Severity(StrEnum):
    """How serious an issue is. Any ERROR makes a report not ok."""

    ERROR = "error"
    WARNING = "warning"
    INFO = "info"


@dataclass(frozen=True)
class PathIssue:
    """One finding. `ref` is None for issues of a whole path or of the set.

    `related` lists other steps involved (e.g. the members of a deadlock cycle).
    """

    ref: StepRef | None
    kind: IssueKind
    severity: Severity
    message: str
    related: tuple[StepRef, ...] = ()


@dataclass(frozen=True)
class CheckReport:
    """Result of checking a path set: issues plus the timeline when one could be projected."""

    issues: tuple[PathIssue, ...] = ()
    timeline: Timeline | None = field(default=None)

    @property
    def ok(self) -> bool:
        """True when no issue is an ERROR."""
        return all(issue.severity is not Severity.ERROR for issue in self.issues)

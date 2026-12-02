"""Turns the planner's decisions into game actions, one tick at a time."""

from collections.abc import Sequence
from typing import Protocol

from ogame_bot.domain.account import Account
from ogame_bot.planner.contracts import Job, StepRef


class ProgressRecorder(Protocol):
    """Persists how far the paths are, so a restart resumes where it stopped."""

    def record_done(self, ref: StepRef) -> None:
        """Mark a step as finished."""
        ...

    def record_units(self, ref: StepRef, built: int) -> None:
        """Add `built` units to the running count of a shipyard step."""
        ...


class TickStrategy(Protocol):
    """A standing order that runs BEFORE path dispatch each tick and has top priority.

    Examples: non-stop cargo production (as many as affordable whenever the shipyard is idle),
    keeping N pathfinders for the expedition slots.
    """

    async def run(self, account: Account, now: float) -> tuple[Job, ...]:
        """Act on `account` (already refreshed) and return the jobs the game accepted."""
        ...


class AccountRunner:
    """The only executor of an `Account`'s paths.

    A tick: run each `standing` strategy in order, then refresh and recompute the view, then
    `next_jobs` and item.upgrade()/build(n). A not-ok result or `GameActionError` stops only that
    job's queue ((planet, QueueKind), or the research queue) for this tick, with no retry; other
    queues continue. Accepted jobs update memory via `account.mark_done` / `account.add_units`,
    then go to `recorder`.
    """

    def __init__(
        self,
        account: Account,
        recorder: ProgressRecorder,
        *,
        standing: Sequence[TickStrategy] = (),
    ) -> None:
        self.account = account
        self.recorder = recorder
        self.standing = tuple(standing)

    async def advance(self, now: float) -> tuple[Job, ...]:
        """Run one tick at `now`; return the jobs the game accepted (standing ones first)."""
        raise NotImplementedError

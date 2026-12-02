"""Turns the planner's decisions into game actions, one tick at a time."""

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


class AccountRunner:
    """Runs an `Account`'s paths: view -> `next_jobs` -> item.upgrade()/build(n).

    Stops at the first not-ok action and never retries it; the next tick decides again from
    fresh state. Unit batches that were queued are recorded through `recorder`.
    """

    def __init__(self, account: Account, recorder: ProgressRecorder) -> None:
        self.account = account
        self.recorder = recorder

    async def advance(self, now: float) -> tuple[Job, ...]:
        """Execute the startable jobs at `now`; return the jobs the game accepted."""
        raise NotImplementedError

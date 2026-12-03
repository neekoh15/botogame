"""Turns the planner's decisions into game actions, one tick at a time."""

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from ogame_bot.domain.account import Account
from ogame_bot.domain.items import Item, LeveledItem, UnitItem
from ogame_bot.domain.order_guard import GuardKey, InFlightGuard
from ogame_bot.domain.queue_status import QueueStatus, observe_queues
from ogame_bot.domain.session_errors import MAX_MESSAGE_CHARS, SESSION_ERRORS, short_message
from ogame_bot.game.contracts import ActionResult
from ogame_bot.game.errors import GameActionError
from ogame_bot.planner.contracts import ItemKey, Job, PathSet, QueueKind, StepRef
from ogame_bot.planner.dispatch import WorldView, next_jobs
from ogame_bot.planner.paths import RESEARCH_SCOPE, is_auto
from ogame_bot.status.head_wait import HeadWait, describe_blocked

logger = logging.getLogger(__name__)

_QueueId = tuple[int, QueueKind]


class ProgressRecorder(Protocol):
    """Persists how far the paths are, so a restart resumes where it stopped."""

    def record_done(self, ref: StepRef) -> None:
        """Mark a step as finished."""
        ...

    def record_units(self, ref: StepRef, built: int) -> None:
        """Add `built` units to the running count of a shipyard step."""
        ...


@dataclass(frozen=True)
class ExecutedOrder:
    """A standing order the game accepted: `amount` of `item` queued on `planet_id`.

    It belongs to no path step, so it never touches path progress.
    """

    planet_id: int
    item: ItemKey
    amount: int


@dataclass(frozen=True)
class TickResult:
    """What one tick did: the standing orders, then the path jobs, both as accepted, and the
    state of every queue once they ran and the heads that did not start (both empty when they
    could not be worked out)."""

    standing: tuple[ExecutedOrder, ...]
    jobs: tuple[Job, ...]
    queues: tuple[QueueStatus, ...] = ()
    waits: tuple[HeadWait, ...] = ()


class TickStrategy(Protocol):
    """A standing order that runs BEFORE path dispatch each tick and has top priority.

    Examples: non-stop cargo production (as many as affordable whenever the shipyard is idle),
    keeping N pathfinders for the expedition slots.
    """

    async def run(self, account: Account, now: float) -> tuple[ExecutedOrder, ...]:
        """Act on `account` (already refreshed) and return the orders the game accepted."""
        ...


class JobVeto(Protocol):
    """Keeps a path job from starting this tick, e.g. an upgrade that would stop the shipyard
    while cargo ships have priority. Reads the state the standing strategies left."""

    def blocks(self, account: Account, job: Job) -> bool:
        """True to hold `job` back; its queue then waits, so no later step jumps the order."""
        ...


class AccountRunner:
    """The only executor of an `Account`'s paths.

    A tick: refresh -> standing strategies -> refresh the touched planets -> world_view ->
    `next_jobs` -> execute with item.upgrade()/build(n).

    A not-ok result or `GameActionError` stops only that job's queue
    ((planet, QueueKind), or the research queue) for this tick, with no retry; other queues
    continue. Accepted path jobs update memory via `account.mark_done` / `account.add_units`,
    then go to `recorder`; standing orders never touch progress.
    """

    def __init__(
        self,
        account: Account,
        recorder: ProgressRecorder,
        *,
        standing: Sequence[TickStrategy] = (),
        vetoes: Sequence[JobVeto] = (),
    ) -> None:
        self.account = account
        self.recorder = recorder
        self.standing = tuple(standing)
        self._vetoes = tuple(vetoes)
        self._in_flight = InFlightGuard()

    async def advance(self, now: float) -> TickResult:
        """Run one tick at `now`; return the standing orders and path jobs the game accepted."""
        await self.account.refresh()
        standing: list[ExecutedOrder] = []
        for strategy in self.standing:
            try:
                standing.extend(await strategy.run(self.account, now))
            except SESSION_ERRORS as error:  # no traceback: a request body may carry the token
                logger.warning(
                    "standing strategy %s failed (%s): %s",
                    type(strategy).__name__,
                    type(error).__name__,
                    short_message(error),
                )
            except Exception:  # one strategy must not abort the tick
                logger.exception("standing strategy %s failed", type(strategy).__name__)
        for planet_id in dict.fromkeys(order.planet_id for order in standing):
            await self.account.planet(planet_id).refresh()
        paths = self.account.path_set()
        view = self.account.world_view()
        jobs = next_jobs(self.account.rules, paths, self.account.progress(), view)
        accepted = await self._execute(jobs, paths, now)
        queues = self._queue_states(paths, view, accepted)
        return TickResult(
            tuple(standing), accepted, queues, self._head_waits(paths, view, accepted)
        )

    def _queue_states(
        self, paths: PathSet, view: WorldView, accepted: Sequence[Job]
    ) -> tuple[QueueStatus, ...]:
        try:
            return observe_queues(
                self.account.rules, paths, self.account.progress(), view, accepted
            )
        except Exception:  # measuring must not abort the tick
            logger.exception("could not classify the queues")
            return ()

    def _head_waits(
        self, paths: PathSet, view: WorldView, accepted: Sequence[Job]
    ) -> tuple[HeadWait, ...]:
        try:
            return describe_blocked(
                self.account.rules, paths, self.account.progress(), view, accepted
            )
        except Exception:  # the status must not abort the tick
            logger.exception("could not describe the blocked heads")
            return ()

    async def _execute(self, jobs: Sequence[Job], paths: PathSet, now: float) -> tuple[Job, ...]:
        accepted: list[Job] = []
        stopped: set[_QueueId] = set()
        for job in jobs:
            step = paths.step(job.ref)
            queue_id = (job.planet_id, step.queue)
            if queue_id in stopped:
                continue
            if any(veto.blocks(self.account, job) for veto in self._vetoes):
                logger.info("%s: held back for the standing orders", job.item)
                stopped.add(queue_id)
                continue
            if self._awaiting_level(job, now):
                stopped.add(queue_id)  # nothing later on this queue jumps the path order
                continue
            if await self._try(job, step.target, now):
                accepted.append(job)
            else:
                stopped.add(queue_id)
        return tuple(accepted)

    def _awaiting_level(self, job: Job, now: float) -> bool:
        """True if an order already accepted for this item has not shown in its level (or, for
        an auto unit batch, its count) yet."""
        try:
            item = self._item_of(job)
        except KeyError:
            return False
        seen = _seen_count(item, job)
        if seen is None or not self._in_flight.blocks(self._guard_key(job), seen, now):
            return False
        logger.info("%s: skipped, an accepted order has not shown in the read yet", job.item)
        return True

    def _guard_key(self, job: Job) -> GuardKey:
        planet_id = None if job.ref.path_id == RESEARCH_SCOPE else job.planet_id
        return (planet_id, job.item)

    async def _try(self, job: Job, target: int, now: float) -> bool:
        """Send `job` to the game; True if accepted (and recorded). Refusals are logged."""
        what = f"{job.item} {job.level_or_amount} on planet {job.planet_id}"
        try:
            item = self._item_of(job)
            result = await _run_item(item, job)
        except (GameActionError, KeyError) as exc:
            logger.warning("%s: error: %s", what, exc)
            return False
        if not result.ok:
            logger.warning("%s: refused: %s", what, _clip(result.message))
            return False
        logger.info("%s: accepted: %s", what, _clip(result.message))
        self._remember(item, job, now)
        if is_auto(job.ref):
            return True  # auto steps belong to no path: nothing to record
        try:
            self._record(job, target, isinstance(item, UnitItem))
        except OSError as exc:
            logger.error("%s: accepted but progress could not be saved: %s", what, exc)
        return True

    def _remember(self, item: Item, job: Job, now: float) -> None:
        key = self._guard_key(job)
        if isinstance(item, LeveledItem):
            self._in_flight.remember(key, job.level_or_amount, now, item.next_duration())
        elif isinstance(item, UnitItem) and is_auto(job.ref):
            self._in_flight.remember(key, item.amount + job.level_or_amount, now)

    def _item_of(self, job: Job) -> Item:
        if job.ref.path_id == RESEARCH_SCOPE:
            return self.account.research[job.item]
        return self.account.planet(job.planet_id).item(job.item)

    def _record(self, job: Job, target: int, is_unit: bool) -> None:
        if is_unit:
            self.account.add_units(job.ref, job.level_or_amount)
            self.recorder.record_units(job.ref, job.level_or_amount)
        elif job.level_or_amount >= target:
            self.account.mark_done(job.ref)
            self.recorder.record_done(job.ref)


def _seen_count(item: Item, job: Job) -> int | None:
    """The read level of a leveled item, or the read count of an auto unit batch; None when the
    order is not guarded (path unit batches are tracked through `units_built`)."""
    if isinstance(item, LeveledItem):
        return item.level
    if isinstance(item, UnitItem) and is_auto(job.ref):
        return item.amount
    return None


def _clip(message: str) -> str:
    """First line of the game's message, cut to `MAX_MESSAGE_CHARS`."""
    return message.splitlines()[0][:MAX_MESSAGE_CHARS] if message else ""


async def _run_item(item: Item, job: Job) -> ActionResult:
    if isinstance(item, UnitItem):
        return await item.build(job.level_or_amount)
    if isinstance(item, LeveledItem):
        return await item.upgrade()
    raise TypeError(f"{job.item} cannot run as a job")

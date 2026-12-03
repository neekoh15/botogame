"""A hung tick times out, goes through recovery and frees the session lock."""

import asyncio

import pytest

from ogame_bot import bot_loop
from ogame_bot.bot_loop import BotLoop
from ogame_bot.domain.path_runner import TickResult


class _HangingRunner:
    """The first `advance` hangs holding the session lock, as a stuck page.evaluate would."""

    def __init__(self, lock: asyncio.Lock) -> None:
        self._lock = lock
        self.calls = 0

    async def advance(self, now: float) -> TickResult:
        self.calls += 1
        if self.calls == 1:
            async with self._lock:
                await asyncio.Event().wait()
        async with self._lock:
            return TickResult((), ())


class _Expeditions:
    async def advance(self) -> tuple:
        return ()


class _Session:
    def __init__(self) -> None:
        self.ensured = 0

    async def ensure_session(self, verify: bool = False) -> None:
        self.ensured += 1


async def _no_sleep(seconds: float) -> None:
    return None


def _loop(lock: asyncio.Lock):
    runner, session = _HangingRunner(lock), _Session()
    loop = BotLoop(runner, _Expeditions(), session, lambda: [], sleep=_no_sleep)
    return loop, runner, session


def test_hung_tick_times_out_releases_lock_and_next_tick_recovers(monkeypatch):
    monkeypatch.setattr(bot_loop, "TICK_TIMEOUT_SECONDS", 0.05)

    async def scenario():
        lock = asyncio.Lock()
        loop, runner, session = _loop(lock)
        wait = await loop.tick()
        assert not lock.locked()
        await loop.tick()
        return wait, runner.calls, session.ensured

    wait, calls, ensured = asyncio.run(scenario())

    assert wait == bot_loop.RECOVERY_BACKOFF_SECONDS[0]
    assert calls == 2
    assert ensured == 1


def test_external_cancellation_is_not_swallowed_by_the_tick_bound():
    async def scenario():
        lock = asyncio.Lock()
        loop, _, _ = _loop(lock)
        task = asyncio.create_task(loop.tick())
        await asyncio.sleep(0.05)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert not lock.locked()

    asyncio.run(scenario())

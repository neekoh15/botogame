"""The loop runs the defense first, survives its failures and shortens the sleep with its wake."""

import asyncio
import functools
import logging

from ogame_bot.bot_loop import BotLoop
from ogame_bot.defense.model import DefenseOutcome
from ogame_bot.domain.path_runner import TickResult


class Runner:
    def __init__(self, order: list[str]) -> None:
        self.order = order

    async def advance(self, now: float) -> TickResult:
        self.order.append("runner")
        return TickResult((), ())


class Expeditions:
    async def advance(self) -> tuple:
        return ()


class Session:
    async def ensure_session(self, verify: bool = False) -> None:
        return None


class Defense:
    def __init__(self, order: list[str], wake=None, fail=False) -> None:
        self.order, self.wake, self.fail = order, wake, fail

    async def check(self, now: float) -> DefenseOutcome:
        self.order.append("defense")
        if self.fail:
            raise ValueError("boom")
        return DefenseOutcome(self.wake, ())


def _loop(defense, order, queue=()):
    return BotLoop(
        Runner(order),
        Expeditions(),
        Session(),
        lambda: list(queue),
        clock=lambda: 7.0,
        defense=defense,
    )


def _sync(test):
    """Run an async test body with `asyncio.run` (no async plugin in the suite)."""

    @functools.wraps(test)
    def wrapper(*args, **kwargs):
        return asyncio.run(test(*args, **kwargs))

    return wrapper


@_sync
async def test_defense_runs_first_and_wake_shortens_sleep():
    order: list[str] = []
    assert await _loop(Defense(order, wake=12.0), order).tick() == 12.0
    assert order == ["defense", "runner"]


@_sync
async def test_wake_keeps_floor_and_cap():
    order: list[str] = []
    assert await _loop(Defense(order, wake=0.5), order).tick() == 5.0
    assert await _loop(Defense(order, wake=9999.0), order).tick() == 60.0


@_sync
async def test_defense_failure_never_stops_the_tick_and_logs_once_per_type(caplog):
    order: list[str] = []
    loop = _loop(Defense(order, fail=True), order, queue=[20.0])
    with caplog.at_level(logging.ERROR):
        assert await loop.tick() == 20.0
        await loop.tick()
    assert order == ["defense", "runner"] * 2
    assert len([r for r in caplog.records if r.name == "ogame_bot.bot_loop"]) == 1

"""BotLoop and its metrics: fed after each good tick, closed on shutdown."""

import asyncio

from ogame_bot.bot_loop import BotLoop
from ogame_bot.domain.path_runner import TickResult


class Runner:
    def __init__(self, fail: bool = False) -> None:
        self._fail = fail

    async def advance(self, now: float) -> TickResult:
        if self._fail:
            raise RuntimeError("boom")
        return TickResult((), ())


class Expeditions:
    async def advance(self) -> tuple:
        return ()


class Session:
    async def ensure_session(self, verify: bool = False) -> None:
        return None


class Metrics:
    def __init__(self) -> None:
        self.ticks: list[float] = []
        self.closed: list[float] = []

    async def after_tick(self, now, result, sent) -> None:
        self.ticks.append(now)

    def close(self, now) -> None:
        self.closed.append(now)


def _loop(metrics, runner, sleep=None):
    async def no_sleep(seconds: float) -> None:
        if sleep is not None:
            await sleep()

    return BotLoop(
        runner,
        Expeditions(),
        Session(),
        lambda: [],
        clock=lambda: 7.0,
        sleep=no_sleep,
        metrics=metrics,
    )


def test_metrics_see_each_good_tick_and_not_a_failed_one():
    metrics = Metrics()
    asyncio.run(_loop(metrics, Runner()).tick())
    asyncio.run(_loop(metrics, Runner(fail=True)).tick())
    assert metrics.ticks == [7.0]


def test_metrics_are_closed_when_the_loop_is_cancelled():
    metrics = Metrics()

    async def cancel() -> None:
        raise asyncio.CancelledError

    asyncio.run(_loop(metrics, Runner(), sleep=cancel).run())
    assert metrics.closed == [7.0]

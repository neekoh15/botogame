"""BotLoop and the plan status: a failure never breaks the tick."""

import asyncio

from ogame_bot.bot_loop import BotLoop
from ogame_bot.domain.path_runner import TickResult


class Runner:
    async def advance(self, now: float) -> TickResult:
        return TickResult((), ())


class Expeditions:
    async def advance(self) -> tuple:
        return ()


class Session:
    async def ensure_session(self, verify: bool = False) -> None:
        return None


class FailingPlanStatus:
    def line(self, now, result):
        raise RuntimeError("status broke")


def _loop(plan_status):
    return BotLoop(
        Runner(), Expeditions(), Session(), lambda: [], clock=lambda: 7.0, plan_status=plan_status
    )


def test_a_failing_plan_status_does_not_break_the_tick():
    wait = asyncio.run(_loop(FailingPlanStatus()).tick())
    assert wait > 0

"""BotLoop and the plan status: the line is logged, and a failure never breaks the tick."""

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
    async def ensure_session(self) -> None:
        return None


class FailingPlanStatus:
    def line(self, now, result):
        raise RuntimeError("status broke")


class SayingPlanStatus:
    def line(self, now, result):
        return "Plan: listo"


def _loop(plan_status):
    return BotLoop(
        Runner(), Expeditions(), Session(), lambda: [], clock=lambda: 7.0, plan_status=plan_status
    )


def test_a_failing_plan_status_is_logged_and_the_tick_goes_on(caplog):
    wait = asyncio.run(_loop(FailingPlanStatus()).tick())
    assert wait > 0
    assert "No pude armar el estado del plan" in caplog.text


def test_the_plan_line_is_logged(caplog):
    caplog.set_level("INFO")
    asyncio.run(_loop(SayingPlanStatus()).tick())
    assert "Plan: listo" in caplog.text

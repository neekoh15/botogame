"""BotLoop publishes a report per tick; a failing publisher never breaks a tick. Without
fastapi/uvicorn the bot wiring still starts."""

import asyncio
import sys

from ogame_bot.__main__ import _load_debug_api, _run_with_api
from ogame_bot.bot_loop import BotLoop, TickReport
from ogame_bot.config import settings_from_env
from ogame_bot.domain.path_runner import TickResult


class Runner:
    def __init__(self, fail: bool = False) -> None:
        self.fail = fail

    async def advance(self, now: float) -> TickResult:
        if self.fail:
            raise ValueError("boom")
        return TickResult((), ())


class Expeditions:
    async def advance(self) -> tuple:
        return ()


class Session:
    async def ensure_session(self) -> None:
        return None


class Recording:
    def __init__(self) -> None:
        self.reports: list[TickReport] = []

    def publish(self, report: TickReport) -> None:
        self.reports.append(report)


class Exploding:
    def publish(self, report: TickReport) -> None:
        raise RuntimeError("publisher broke")


def _loop(publisher, fail=False):
    return BotLoop(
        Runner(fail), Expeditions(), Session(), lambda: [], clock=lambda: 7.0, publisher=publisher
    )


def test_a_good_tick_publishes_its_result():
    recording = Recording()
    asyncio.run(_loop(recording).tick())
    assert recording.reports[0].result == TickResult((), ())
    assert recording.reports[0].error is None


def test_a_failed_tick_publishes_the_error_type_only():
    recording = Recording()
    asyncio.run(_loop(recording, fail=True).tick())
    assert recording.reports[0].result is None
    assert recording.reports[0].error == "ValueError"


def test_a_failing_publisher_does_not_break_the_tick():
    assert asyncio.run(_loop(Exploding()).tick()) > 0


def test_without_fastapi_the_api_is_skipped_and_the_bot_runs(monkeypatch, caplog):
    monkeypatch.setitem(sys.modules, "ogame_bot.debug_api.wiring", None)  # makes the import fail
    api = _load_debug_api(settings_from_env({}), None, lambda: None, lambda: {})
    assert api is None
    assert "falta fastapi/uvicorn" in caplog.text
    ran = []

    class Bot:
        async def run(self) -> None:
            ran.append(True)

    asyncio.run(_run_with_api(Bot(), api))
    assert ran == [True]

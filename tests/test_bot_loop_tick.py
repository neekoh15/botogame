"""Bot loop: sleep computation, tick order, session recovery and survival of failures."""

import asyncio

import pytest

from ogame_bot.bot_loop import BotLoop, next_sleep
from ogame_bot.domain.path_runner import TickResult
from ogame_bot.game.errors import TokenError
from ogame_bot.gameforge import NotAuthenticatedError


@pytest.mark.parametrize(
    ("finishes_in", "expected"),
    [
        ([], 60.0),
        ([200.0, 90.0], 60.0),
        ([30.0, 400.0], 30.0),
        ([1.0], 5.0),
        ([-3.0], 5.0),
    ],
)
def test_next_sleep(finishes_in, expected):
    assert next_sleep(finishes_in) == expected


class Recorder:
    """Shared call log, so the order across collaborators can be asserted."""

    def __init__(self) -> None:
        self.calls: list[str] = []


class FakeRunner:
    def __init__(self, calls: Recorder, outcomes: list[Exception | None]) -> None:
        self._calls = calls
        self._outcomes = outcomes

    async def advance(self, now: float) -> TickResult:
        self._calls.calls.append("runner")
        outcome = self._outcomes.pop(0) if self._outcomes else None
        if outcome is not None:
            raise outcome
        return TickResult((), ())


class FakeExpeditions:
    def __init__(self, calls: Recorder) -> None:
        self._calls = calls

    async def advance(self) -> tuple:
        self._calls.calls.append("expeditions")
        return ()


class FakeSession:
    def __init__(self, calls: Recorder, error: Exception | None = None) -> None:
        self._calls = calls
        self._error = error

    async def ensure_session(self, verify: bool = False) -> None:
        self._calls.calls.append("ensure")
        if self._error is not None:
            raise self._error


def make_loop(outcomes, ends=(), sleep=None, ensure_error=None):
    calls = Recorder()
    loop = BotLoop(
        FakeRunner(calls, list(outcomes)),
        FakeExpeditions(calls),
        FakeSession(calls, ensure_error),
        lambda: list(ends),
        clock=lambda: 1000.0,
        sleep=sleep or _no_sleep,
    )
    return loop, calls.calls


async def _no_sleep(seconds: float) -> None:
    return None


def test_tick_runs_runner_then_expeditions_and_returns_sleep():
    loop, calls = make_loop([], ends=[42.0])

    assert asyncio.run(loop.tick()) == 42.0
    assert calls == ["runner", "expeditions"]


def test_token_error_ensures_session_and_retries_once():
    loop, calls = make_loop([TokenError("x"), None])

    asyncio.run(loop.tick())

    assert calls == ["runner", "ensure", "runner", "expeditions"]


def test_second_token_error_is_swallowed_and_next_tick_still_runs():
    loop, calls = make_loop([TokenError("x"), TokenError("y"), None])

    assert asyncio.run(loop.tick()) == 60.0
    assert calls == ["runner", "ensure", "runner"]
    asyncio.run(loop.tick())
    assert calls[-2:] == ["runner", "expeditions"]


def test_other_errors_do_not_stop_the_loop():
    loop, calls = make_loop([RuntimeError("boom")])

    assert asyncio.run(loop.tick()) == 60.0
    assert "ensure" not in calls


def test_cancellation_ends_run_cleanly():
    slept: list[float] = []

    async def sleep(seconds: float) -> None:
        slept.append(seconds)
        if len(slept) == 2:
            raise asyncio.CancelledError

    loop, calls = make_loop([RuntimeError("boom")], sleep=sleep)

    asyncio.run(loop.run())

    assert calls.count("runner") == 2
    assert slept == [60.0, 60.0]


def test_auth_failure_during_recovery_stops_the_loop():
    loop, calls = make_loop(
        [TokenError("x")], sleep=_no_sleep, ensure_error=NotAuthenticatedError("expired")
    )

    with pytest.raises(NotAuthenticatedError):
        asyncio.run(loop.run())

    assert calls == ["runner", "ensure"]


def test_failed_recoveries_back_off_and_a_good_tick_resets():
    loop, _ = make_loop([TokenError("x")] * 6, ensure_error=RuntimeError("lobby down"))
    waits = [asyncio.run(loop.tick()) for _ in range(6)]
    assert waits == [60.0, 120.0, 300.0, 600.0, 600.0, 600.0]

    loop, _ = make_loop(
        [TokenError("x"), TokenError("x"), TokenError("x"), None, TokenError("x")],
        ensure_error=RuntimeError("lobby down"),
    )
    for _ in range(3):
        asyncio.run(loop.tick())
    assert asyncio.run(loop.tick()) == 60.0
    assert asyncio.run(loop.tick()) == 60.0

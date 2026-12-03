import asyncio
import functools
import logging

import pytest

from ogame_bot.defense.config import DefenseConfig, DefenseMode
from ogame_bot.defense.watch import DUMP_INTERVAL_S, ThreatWatch
from ogame_bot.game.contracts import Coords, EventCounts, EventSnapshot, FleetEvent, Mission

HOME = Coords(1, 2, 3)
ENEMY = Coords(9, 9, 9)
SERVER = 5_000_000  # unrelated to the local clock
LOCAL = 100.0


def _attack(fleet_id=1, arrival=SERVER + 1000) -> FleetEvent:
    return FleetEvent(fleet_id, Mission.ATTACK, ENEMY, HOME, arrival, False, True, 5)


def _landing(arrival) -> FleetEvent:
    return FleetEvent(50, Mission.EXPEDITION, HOME, HOME, arrival, True, False, 3)


class FakeSource:
    def __init__(self) -> None:
        self.hostile = 0
        self.server_time = SERVER
        self.events: tuple[FleetEvent, ...] = ()
        self.calls: list[str] = []

    async def counts(self) -> EventCounts:
        self.calls.append("counts")
        return EventCounts(hostile=self.hostile)

    async def snapshot(self) -> EventSnapshot:
        self.calls.append("snapshot")
        return EventSnapshot(self.server_time, self.events)

    async def event_html(self) -> str:
        self.calls.append("html")
        return "<script>x</script><tr/>"


class Journal:
    def __init__(self) -> None:
        self.records: list[tuple[str, int]] = []

    def threat_new(self, threat, now) -> None:
        self.records.append(("new", threat.fleet_id))

    def threat_gone(self, threat, now) -> None:
        self.records.append(("gone", threat.fleet_id))


def _watch(source, config=None, dumps=None, journal=None):
    return ThreatWatch(
        source,
        lambda: [HOME],
        config or DefenseConfig(),
        journal if journal is not None else Journal(),
        (dumps if dumps is not None else []).append,
    )


def _sync(test):
    """Run an async test body with `asyncio.run` (no async plugin in the suite)."""

    @functools.wraps(test)
    def wrapper(*args, **kwargs):
        return asyncio.run(test(*args, **kwargs))

    return wrapper


@_sync
async def test_no_hostile_only_reads_counts():
    source = FakeSource()
    outcome = await _watch(source).check(LOCAL)
    assert source.calls == ["counts"]
    assert (outcome.wake_in, outcome.threats) == (None, ())


@_sync
async def test_off_makes_no_requests():
    source = FakeSource()
    source.hostile = 1
    outcome = await _watch(source, DefenseConfig(mode=DefenseMode.OFF)).check(LOCAL)
    assert source.calls == []
    assert outcome.wake_in is None


@_sync
async def test_threat_logged_once_journaled_and_gone_reported(caplog):
    source, journal = FakeSource(), Journal()
    watch = _watch(source, journal=journal)
    source.hostile, source.events = 1, (_attack(),)
    with caplog.at_level(logging.INFO):
        first = await watch.check(LOCAL)
        await watch.check(LOCAL + 60)
        warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
        assert len(warnings) == 1
        assert not [r for r in caplog.records if r.levelno == logging.INFO]
        assert source.calls == ["counts", "snapshot"] * 2
        source.hostile, source.events = 0, ()
        gone = await watch.check(LOCAL + 120)
    assert [t.fleet_id for t in first.threats] == [1]
    assert journal.records == [("new", 1), ("gone", 1)]
    assert len([r for r in caplog.records if r.levelno == logging.INFO]) == 1
    assert gone.threats == () and watch.threats == ()


@_sync
async def test_wake_in_is_server_relative():
    source = FakeSource()
    source.hostile, source.events = 1, (_attack(arrival=SERVER + 1000),)
    watch = _watch(source, DefenseConfig(act_window_s=600, depart_before_s=180))
    # soonest moment ahead: the act window starts 400 s from now
    assert (await watch.check(LOCAL)).wake_in == 400
    source.server_time = SERVER + 450  # 550 s left: depart (370 s) is the next moment
    assert (await watch.check(LOCAL)).wake_in == 370
    source.server_time = SERVER + 850  # 150 s left: only impact + land_after remains
    assert (await watch.check(LOCAL)).wake_in == 330


@_sync
async def test_own_landing_before_impact_wakes_just_after_it():
    source = FakeSource()
    source.hostile = 1
    source.events = (_attack(arrival=SERVER + 1000), _landing(SERVER + 100))
    assert (await _watch(source).check(LOCAL)).wake_in == 103


@_sync
async def test_hostile_without_threat_errors_once_and_dumps_rate_limited(caplog):
    source, dumps = FakeSource(), []
    source.hostile = 2
    watch = _watch(source, dumps=dumps)
    with caplog.at_level(logging.INFO):
        await watch.check(LOCAL)
        await watch.check(LOCAL + 60)
        errors = [r for r in caplog.records if r.levelno == logging.ERROR]
        assert len(errors) == 1 and len(dumps) == 1 and "<script>" not in dumps[0]
        await watch.check(LOCAL + DUMP_INTERVAL_S + 1)
    assert len(dumps) == 2


@_sync
async def test_act_mode_behaves_as_detect_with_one_error(caplog):
    source = FakeSource()
    source.hostile, source.events = 1, (_attack(),)
    watch = _watch(source, DefenseConfig(mode=DefenseMode.ACT))
    with caplog.at_level(logging.INFO):
        first = await watch.check(LOCAL)
        await watch.check(LOCAL + 60)
    assert len(first.threats) == 1
    assert len([r for r in caplog.records if r.levelno == logging.ERROR]) == 1


@_sync
async def test_source_errors_propagate_to_the_loop():
    class Broken(FakeSource):
        async def counts(self):
            raise RuntimeError("down")

    with pytest.raises(RuntimeError):
        await _watch(Broken()).check(LOCAL)

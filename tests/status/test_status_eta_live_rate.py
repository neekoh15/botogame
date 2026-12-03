"""The plan line's income: the live rate of the paying planet, the estimator only as fallback."""

from types import SimpleNamespace

from ogame_bot.domain.path_runner import TickResult
from ogame_bot.planner.contracts import Amounts, QueueKind, WaitReason
from ogame_bot.status.head_wait import HeadWait
from ogame_bot.status.reporter import PlanReporter

PLANET_ID = 7
RESEARCH_ID = 9


def _planet(planet_id, rate):
    return SimpleNamespace(
        id=planet_id, path=object(), coords="1:2:3", stock=Amounts(), rate=rate,
        queued_jobs=lambda: [],
    )


def _entry(queue, rates, estimator=None):
    planets = {pid: _planet(pid, rate) for pid, rate in rates.items()}
    account = SimpleNamespace(
        planets=planets,
        planet=lambda pid: planets[pid],
        research_planet_id=RESEARCH_ID,
        research_path=object() if queue is QueueKind.RESEARCH else None,
        research={},
        path_set=lambda: SimpleNamespace(step=lambda ref: None),
        auto_plan=lambda: None,
    )
    wait_planet = RESEARCH_ID if queue is QueueKind.RESEARCH else PLANET_ID
    wait = HeadWait(
        wait_planet, queue, "x", 1, WaitReason.RESOURCES, cost=Amounts(metal=1000)
    )
    reporter = PlanReporter(account, str, lambda: None, estimator=estimator)
    return reporter._waiting_entry("label", wait)


def test_live_rate_of_the_paying_planet_is_used():
    entry = _entry(QueueKind.BUILDING, {PLANET_ID: Amounts(metal=2.0)})
    assert entry.rate == Amounts(metal=2.0)


def test_research_uses_the_research_planet_rate():
    rates = {PLANET_ID: Amounts(metal=1.0), RESEARCH_ID: Amounts(metal=5.0)}
    assert _entry(QueueKind.RESEARCH, rates).rate == Amounts(metal=5.0)


def test_unknown_rate_falls_back_to_the_estimator():
    estimator = SimpleNamespace(rate=lambda key: Amounts(metal=3.0) if key == PLANET_ID else None)
    entry = _entry(QueueKind.BUILDING, {PLANET_ID: None}, estimator)
    assert entry.rate == Amounts(metal=3.0)


def test_zero_rate_with_something_missing_does_not_crash():
    from ogame_bot.status.plan import format_entry

    entry = _entry(QueueKind.BUILDING, {PLANET_ID: Amounts()})
    assert format_entry(entry)

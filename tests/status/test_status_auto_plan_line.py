"""The plan line over auto steps: the reason they carry and the cap that blocks a head."""

from types import SimpleNamespace

import pytest

from ogame_bot.domain.path_runner import TickResult
from ogame_bot.planner.auto.contracts import AutoPlan, AutoReason, AutoStep, CapReached
from ogame_bot.planner.contracts import Amounts, QueuedJob, QueueKind, WaitReason
from ogame_bot.planner.paths import PathStep
from ogame_bot.status.head_wait import HeadWait
from ogame_bot.status.reporter import PlanReporter

PLANET_ID = 7


def _name(key: str) -> str:
    return f"<{key}>"


def _account(plan, queued=()):
    planet = SimpleNamespace(
        id=PLANET_ID,
        path=object(),
        coords="1:2:3",
        stock=Amounts(),
        queued_jobs=lambda: list(queued),
    )
    return SimpleNamespace(
        planets={PLANET_ID: planet},
        planet=lambda _id: planet,
        research_path=None,
        research={},
        path_set=lambda: SimpleNamespace(step=lambda ref: None),
        auto_plan=lambda: plan,
    )


def _line(account, waits=()):
    reporter = PlanReporter(account, _name, lambda: None)
    return reporter.line(0.0, TickResult(standing=(), jobs=(), waits=tuple(waits)))


def _auto(reason, queue, item, for_item=None, for_level=None):
    step = AutoStep(PLANET_ID, PathStep("auto.x", item, queue, 4), reason, for_item, for_level)
    return AutoPlan(paths=None, steps=(step,))


def _wait(queue, item, level):
    return HeadWait(PLANET_ID, queue, item, level, WaitReason.RESOURCES, cost=Amounts(metal=500))


@pytest.mark.parametrize(
    ("reason", "queue", "item", "for_item"),
    [
        (AutoReason.STORAGE_FOR_COST, QueueKind.BUILDING, "metalStorage", "metalMine"),
        (AutoReason.STORAGE_FILLING, QueueKind.BUILDING, "metalStorage", None),
        (AutoReason.ENERGY_DEFICIT, QueueKind.SHIPYARD, "solarSatellite", None),
    ],
)
def test_waiting_auto_entry_shows_its_reason(reason, queue, item, for_item):
    plan = _auto(reason, queue, item, for_item, 22 if for_item else None)
    line = _line(_account(plan), [_wait(queue, item, 4)])
    entry = next(part for part in line.split(" | ") if f"<{item}>" in part)
    assert "faltan" in entry
    assert ";" in entry
    if for_item:
        assert f"<{for_item}> 22" in entry


def test_running_auto_entry_shows_its_reason():
    plan = _auto(AutoReason.STORAGE_FOR_COST, QueueKind.BUILDING, "metalStorage", "metalMine", 22)
    queued = [QueuedJob(QueueKind.BUILDING, PLANET_ID, "metalStorage", 4, 600.0)]
    line = _line(_account(plan, queued))
    assert "en curso" in line
    assert "<metalMine> 22" in line


def test_path_entry_has_no_reason_without_auto_plan():
    line = _line(_account(None), [_wait(QueueKind.BUILDING, "metalMine", 5)])
    assert "<metalMine> 5 (faltan" in line
    assert ";" not in line


def test_head_blocked_by_cap_shows_the_cap_not_an_eta():
    cap = CapReached(PLANET_ID, QueueKind.BUILDING, "metalStorage", 12, 11, "metalMine", 22)
    plan = AutoPlan(paths=None, caps_reached=(cap,))
    line = _line(_account(plan), [_wait(QueueKind.BUILDING, "metalMine", 22)])
    assert "<metalStorage>" in line
    assert "faltan" not in line
    assert "calculando" not in line

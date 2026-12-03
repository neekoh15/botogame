"""PlanReporter over a real account and runner: the line it says and when it stays quiet."""

import asyncio

from ogame_bot.domain.path_runner import AccountRunner
from ogame_bot.domain.progress_store import JsonProgressRecorder
from ogame_bot.game.contracts import Resources
from ogame_bot.planner.contracts import QueuedJob, QueueKind
from ogame_bot.status.fleet_probe import ExpeditionSlots
from ogame_bot.status.names import spanish_names
from ogame_bot.status.reporter import PlanReporter

RESEARCH = """
[path]
scope = "research"
version = 1

[[step]]
id = "r1"
item = "energyTechnology"
queue = "research"
target = 1
"""

PLANET = """
[path]
scope = "planet-1"
version = 1

[[step]]
id = "b1"
item = "metalMine"
queue = "building"
target = 3
"""

LAB = {"researchLaboratory": 1}
POOR = Resources(metal=100, crystal=100, deuterium=100)
RICH = Resources(metal=1_000_000, crystal=1_000_000, deuterium=1_000_000)


def _setup(make_real_account, tmp_path, resources, levels=LAB, slots=None):
    account, _ = make_real_account(levels, resources, RESEARCH, PLANET)
    runner = AccountRunner(account, JsonProgressRecorder(tmp_path / "progress.json"))
    return PlanReporter(account, spanish_names(), lambda: slots), runner


def _tick(reporter, runner, now):
    result = asyncio.run(runner.advance(now))
    return reporter.line(now, result)


def test_unaffordable_head_shows_what_is_missing_and_calculating(make_real_account, tmp_path):
    reporter, runner = _setup(make_real_account, tmp_path, POOR)
    line = _tick(reporter, runner, 1000.0)
    assert line is not None
    assert "Investigacion -> Tecnología de energía 1 (faltan" in line
    assert "cristal" in line
    assert "calculando" in line
    assert "Astillero -> sin orden (cargueros desde Astrofisica 1)" in line
    assert "Expediciones -> esperando Astrofisica 1" in line


def test_same_plan_is_not_logged_again_until_it_changes(make_real_account, tmp_path):
    reporter, runner = _setup(make_real_account, tmp_path, POOR)
    assert _tick(reporter, runner, 1000.0) is not None
    runner.account.planet(1).port.queued = (
        QueuedJob(QueueKind.BUILDING, 1, "metalMine", 1, 100.0),  # the order just accepted runs
    )
    assert _tick(reporter, runner, 1060.0) is None


def test_affordable_heads_start_and_show_as_running(make_real_account, tmp_path):
    reporter, runner = _setup(make_real_account, tmp_path, RICH)
    line = _tick(reporter, runner, 1000.0)
    assert line is not None
    assert "Investigacion -> Tecnología de energía 1 (en curso, termina" in line
    assert "Edificios -> Mina de metal 1 (en curso, termina" in line


def test_expeditions_line_shows_slots_once_astrophysics_is_known(make_real_account, tmp_path):
    levels = {**LAB, "astrophysicsTechnology": 1}
    reporter, runner = _setup(
        make_real_account, tmp_path, POOR, levels=levels, slots=ExpeditionSlots(2, 4)
    )
    assert "Expediciones -> 2/4 en vuelo" in (_tick(reporter, runner, 1000.0) or "")

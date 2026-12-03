"""PlanReporter over a real account and runner: the entries it reports and when it stays quiet.

The formatted wording is not asserted: `format_plan` is swapped for one that hands back the entries.
"""

import asyncio

import pytest

from ogame_bot.domain.path_runner import AccountRunner
from ogame_bot.domain.progress_store import JsonProgressRecorder
from ogame_bot.game.contracts import Resources
from ogame_bot.planner.contracts import QueuedJob, QueueKind
from ogame_bot.status import reporter as reporter_module
from ogame_bot.status.fleet_probe import ExpeditionSlots
from ogame_bot.status.reporter import PlanReporter
from tests.fakes import LAB, PLANET, RESEARCH

POOR = Resources(metal=100, crystal=100, deuterium=100)
RICH = Resources(metal=1_000_000, crystal=1_000_000, deuterium=1_000_000)


@pytest.fixture(autouse=True)
def _entries_instead_of_text(monkeypatch):
    monkeypatch.setattr(reporter_module, "format_plan", lambda entries: entries)


def _setup(make_real_account, tmp_path, resources, levels=LAB, slots=None):
    account, _ = make_real_account(levels, resources, RESEARCH, PLANET)
    runner = AccountRunner(account, JsonProgressRecorder(tmp_path / "progress.json"))
    return PlanReporter(account, lambda key: f"<{key}>", lambda: slots), runner


def _tick(reporter, runner, now):
    result = asyncio.run(runner.advance(now))
    return reporter.line(now, result)


def test_unaffordable_head_shows_what_is_missing_and_calculating(make_real_account, tmp_path):
    reporter, runner = _setup(make_real_account, tmp_path, POOR)
    entries = _tick(reporter, runner, 1000.0)
    assert entries is not None
    research, building, shipyard, expeditions = entries
    assert "<energyTechnology>" in research.item
    assert research.finishes_at is None
    assert research.missing is not None and research.missing.crystal > 0
    assert research.rate is None  # income not estimated yet: shown as "calculating"
    assert shipyard.missing is None and shipyard.text
    assert expeditions.missing is None and expeditions.text


def test_same_plan_is_not_logged_again_until_it_changes(make_real_account, tmp_path):
    reporter, runner = _setup(make_real_account, tmp_path, POOR)
    assert _tick(reporter, runner, 1000.0) is not None
    runner.account.planet(1).port.queued = (
        QueuedJob(QueueKind.BUILDING, 1, "metalMine", 1, 100.0),  # the order just accepted runs
    )
    assert _tick(reporter, runner, 1060.0) is None


def test_affordable_heads_start_and_show_as_running(make_real_account, tmp_path):
    reporter, runner = _setup(make_real_account, tmp_path, RICH)
    entries = _tick(reporter, runner, 1000.0)
    assert entries is not None
    research, building = entries[0], entries[1]
    assert "<energyTechnology>" in research.item and research.finishes_at is not None
    assert "<metalMine>" in building.item and building.finishes_at is not None


def test_expeditions_line_shows_slots_once_astrophysics_is_known(make_real_account, tmp_path):
    levels = {**LAB, "astrophysicsTechnology": 1}
    reporter, runner = _setup(
        make_real_account, tmp_path, POOR, levels=levels, slots=ExpeditionSlots(2, 4)
    )
    entries = _tick(reporter, runner, 1000.0)
    expeditions = entries[-1]
    assert "2" in expeditions.text and "4" in expeditions.text  # in flight / slots

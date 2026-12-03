"""Auto steps through Account and AccountRunner: ordered first, never recorded, guarded."""

import asyncio
from dataclasses import replace

from ogame_bot.domain.path_runner import AccountRunner
from ogame_bot.domain.progress_store import JsonProgressRecorder
from ogame_bot.game.contracts import Resources
from ogame_bot.planner.auto.contracts import AutoInputs, AutoPlan, AutoReason, AutoStep
from ogame_bot.planner.contracts import QueueKind, StepRef
from ogame_bot.planner.paths import PathStep, auto_step_id, is_auto
from tests.domain.test_domain_runner_tick import LAB, PLANET, RESEARCH

RICH = Resources(metal=1_000_000, crystal=1_000_000, deuterium=1_000_000)
STORAGE = "metalStorage"
SATELLITE = "solarSatellite"
BATCH = 3
SHIPYARD_LEVELS = {**LAB, "shipyard": 1}


class FakePlanner:
    """Puts the given auto steps in front of planet 1's path."""

    def __init__(self, *steps: PathStep) -> None:
        self.steps = steps
        self.inputs: list[AutoInputs] = []

    def plan(self, inputs: AutoInputs) -> AutoPlan:
        self.inputs.append(inputs)
        path = inputs.paths.planets[1]
        merged = replace(path, steps=(*self.steps, *path.steps))
        planets = {**inputs.paths.planets, 1: merged}
        autos = tuple(AutoStep(1, s, AutoReason.STORAGE_FILLING) for s in self.steps)
        return AutoPlan(replace(inputs.paths, planets=planets), autos)


class BrokenPlanner:
    def plan(self, inputs: AutoInputs) -> AutoPlan:
        raise RuntimeError("boom")


def _storage_step() -> PathStep:
    return PathStep(auto_step_id(STORAGE, 1), STORAGE, QueueKind.BUILDING, 1)


def _satellite_step() -> PathStep:
    return PathStep(auto_step_id(SATELLITE, BATCH), SATELLITE, QueueKind.SHIPYARD, BATCH)


def _runner(account, tmp_path):
    recorder = JsonProgressRecorder(tmp_path / "progress.json")
    return AccountRunner(account, recorder), recorder


def _orders(port, item):
    return [call for call in port.calls if call[1] == item]


def test_auto_storage_starts_before_the_path_head(make_real_account, tmp_path):
    account, port = make_real_account(LAB, RICH, RESEARCH, PLANET)
    account.auto_planner = FakePlanner(_storage_step())
    runner, _ = _runner(account, tmp_path)
    result = asyncio.run(runner.advance(0.0))
    assert STORAGE in [j.item for j in result.jobs]
    assert not _orders(port, "metalMine")


def test_accepted_auto_steps_never_reach_the_recorder(make_real_account, tmp_path):
    account, port = make_real_account(SHIPYARD_LEVELS, RICH, RESEARCH, PLANET)
    account.auto_planner = FakePlanner(_storage_step(), _satellite_step())
    runner, recorder = _runner(account, tmp_path)
    asyncio.run(runner.advance(0.0))
    assert _orders(port, STORAGE) and _orders(port, SATELLITE)
    assert not any(is_auto(ref) for ref in recorder.progress.done)
    assert not any(is_auto(ref) for ref in recorder.progress.units_built)
    assert account.progress().units_built == {}


def test_path_step_at_its_level_is_done_despite_an_unfinished_auto_step(make_real_account):
    account, _ = make_real_account({**LAB, "metalMine": 3}, RICH, RESEARCH, PLANET)
    account.auto_planner = FakePlanner(_storage_step())
    asyncio.run(account.refresh())
    assert StepRef("planet-1", "b1") in account.progress().done
    assert account.path_set().planets[1].steps[0].item == STORAGE


def test_stale_read_does_not_order_an_accepted_auto_step_again(make_real_account, tmp_path):
    account, port = make_real_account(SHIPYARD_LEVELS, RICH, RESEARCH, PLANET)
    account.auto_planner = FakePlanner(_storage_step(), _satellite_step())
    runner, _ = _runner(account, tmp_path)
    asyncio.run(runner.advance(0.0))
    asyncio.run(runner.advance(60.0))  # stale: nothing shows yet, queues read idle
    assert len(_orders(port, STORAGE)) == 1
    assert len(_orders(port, SATELLITE)) == 1


def test_satellite_batch_is_ordered_again_once_the_count_shows(make_real_account, tmp_path):
    account, port = make_real_account(SHIPYARD_LEVELS, RICH, RESEARCH, PLANET)
    account.auto_planner = FakePlanner(_satellite_step())
    runner, _ = _runner(account, tmp_path)
    asyncio.run(runner.advance(0.0))
    port.levels[SATELLITE] = BATCH  # the batch landed
    asyncio.run(runner.advance(60.0))
    assert len(_orders(port, SATELLITE)) == 2


def test_failing_planner_falls_back_to_the_toml_paths(make_real_account, tmp_path):
    account, _ = make_real_account(LAB, RICH, RESEARCH, PLANET)
    account.auto_planner = BrokenPlanner()
    runner, _ = _runner(account, tmp_path)
    result = asyncio.run(runner.advance(0.0))
    assert account.auto_plan() is None
    assert [j.item for j in result.jobs] == ["energyTechnology", "metalMine"]


def test_plan_is_worked_out_once_per_refresh_from_the_base_paths(make_real_account):
    account, _ = make_real_account(LAB, RICH, RESEARCH, PLANET)
    planner = FakePlanner(_storage_step())
    account.auto_planner = planner
    asyncio.run(account.refresh())
    assert len(planner.inputs) == 1
    assert planner.inputs[0].paths.planets[1].steps[0].id == "b1"
    plan = account.auto_plan()
    assert plan is not None and account.path_set() is plan.paths
    account.progress()
    account.world_view()
    assert len(planner.inputs) == 1

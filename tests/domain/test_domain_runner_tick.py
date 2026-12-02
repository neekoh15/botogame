"""AccountRunner.advance: tick order, queue isolation on failure, progress recording."""

import asyncio

from ogame_bot.domain.path_runner import AccountRunner, ExecutedOrder
from ogame_bot.domain.progress_store import JsonProgressRecorder
from ogame_bot.game.contracts import ActionResult, Resources
from ogame_bot.game.errors import GameActionError
from ogame_bot.planner.contracts import StepRef

RICH = Resources(metal=1_000_000, crystal=1_000_000, deuterium=1_000_000)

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

SHIPS = """
[path]
scope = "planet-1"
version = 1

[[step]]
id = "s1"
item = "transporterSmall"
queue = "shipyard"
target = 5
"""

LAB = {"researchLaboratory": 1}


def _runner(account, tmp_path, standing=()):
    recorder = JsonProgressRecorder(tmp_path / "progress.json")
    return AccountRunner(account, recorder, standing=standing), recorder


def test_tick_order_refresh_standing_touched_refresh_then_jobs(make_real_account, tmp_path):
    account, port = make_real_account(LAB, RICH, RESEARCH, PLANET)
    events: list[str] = []
    original = {"resources": port.resources, "research": port.research}

    async def resources():
        events.append("refresh")
        return await original["resources"]()

    async def research(key):
        events.append("research")
        return await original["research"](key)

    port.resources, port.research = resources, research

    class Standing:
        async def run(self, acc, now):
            events.append("standing")
            return (ExecutedOrder(1, "transporterSmall", 1),)

    runner, _ = _runner(account, tmp_path, [Standing()])
    result = asyncio.run(runner.advance(0.0))
    assert events == ["refresh", "standing", "refresh", "research"]
    assert result.standing == (ExecutedOrder(1, "transporterSmall", 1),)
    assert [job.item for job in result.jobs] == ["energyTechnology", "metalMine"]


def test_refused_job_stops_only_its_queue(make_real_account, tmp_path):
    account, port = make_real_account(LAB, RICH, RESEARCH, PLANET)
    original = port.research

    async def refuse_research(key):
        await original(key)
        return ActionResult(ok=False, message="no")

    port.research = refuse_research
    runner, recorder = _runner(account, tmp_path)
    result = asyncio.run(runner.advance(0.0))
    assert [job.item for job in result.jobs] == ["metalMine"]
    assert recorder.progress.done == frozenset()


def test_game_error_stops_only_its_queue(make_real_account, tmp_path):
    account, port = make_real_account(LAB, RICH, RESEARCH, PLANET)

    async def explode(key):
        raise GameActionError("boom")

    port.build_building = explode
    runner, _ = _runner(account, tmp_path)
    result = asyncio.run(runner.advance(0.0))
    assert [job.item for job in result.jobs] == ["energyTechnology"]


def test_failing_strategy_does_not_abort_the_tick(make_real_account, tmp_path):
    account, _ = make_real_account(LAB, RICH, RESEARCH, PLANET)

    class Broken:
        async def run(self, acc, now):
            raise RuntimeError("boom")

    runner, _ = _runner(account, tmp_path, [Broken()])
    result = asyncio.run(runner.advance(0.0))
    assert result.standing == ()
    assert [job.item for job in result.jobs] == ["energyTechnology", "metalMine"]


def test_recorder_failure_after_acceptance_keeps_the_rest_of_the_tick(make_real_account, tmp_path):
    account, _ = make_real_account({**LAB, "metalMine": 2}, RICH, RESEARCH, PLANET)
    runner, recorder = _runner(account, tmp_path)

    def fail(ref):
        raise OSError("disk full")

    recorder.record_done = fail
    result = asyncio.run(runner.advance(0.0))
    # research (target 1) and metalMine (2 -> 3, target) both finish; both recorders fail
    assert [job.item for job in result.jobs] == ["energyTechnology", "metalMine"]


def test_step_is_marked_done_only_when_the_job_reaches_the_target(make_real_account, tmp_path):
    ref = StepRef("planet-1", "b1")
    account, _ = make_real_account(LAB, RICH, RESEARCH, PLANET)
    runner, recorder = _runner(account, tmp_path)
    asyncio.run(runner.advance(0.0))  # metalMine 0 -> 1 of target 3
    assert ref not in recorder.progress.done
    assert ref not in account.planet(1).progress.done

    account, _ = make_real_account({**LAB, "metalMine": 2}, RICH, RESEARCH, PLANET)
    runner, recorder = _runner(account, tmp_path)
    asyncio.run(runner.advance(0.0))  # metalMine 2 -> 3 reaches the target
    assert ref in recorder.progress.done
    assert ref in account.planet(1).progress.done


def test_shipyard_batch_is_counted_and_persisted(make_real_account, tmp_path):
    ref = StepRef("planet-1", "s1")
    levels = {"shipyard": 2, "combustionDriveTechnology": 2}
    stock = Resources(metal=6000, crystal=6000)  # 3 small cargo of the 5 wanted
    account, port = make_real_account(levels, stock, RESEARCH.split("[[step]]")[0], SHIPS)
    runner, recorder = _runner(account, tmp_path)
    result = asyncio.run(runner.advance(0.0))
    assert port.calls == [("build_units", "transporterSmall", 3)]
    assert result.jobs[0].level_or_amount == 3
    assert account.planet(1).progress.units_built[ref] == 3
    reloaded = JsonProgressRecorder(tmp_path / "progress.json")
    assert reloaded.progress.units_built[ref] == 3

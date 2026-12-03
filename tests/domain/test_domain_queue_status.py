"""Queue states after a tick: busy, waiting for resources, idle for another reason."""

import asyncio

from ogame_bot.domain.path_runner import AccountRunner
from ogame_bot.domain.progress_store import JsonProgressRecorder
from ogame_bot.domain.queue_status import QueueState
from ogame_bot.game.contracts import Resources
from ogame_bot.planner.contracts import QueueKind

RICH = Resources(metal=1_000_000, crystal=1_000_000, deuterium=1_000_000)
LAB = {"researchLaboratory": 1}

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


def _states(account, tmp_path):
    runner = AccountRunner(account, JsonProgressRecorder(tmp_path / "progress.json"))
    result = asyncio.run(runner.advance(0.0))
    return {status.queue: status.state for status in result.queues}


def test_started_jobs_are_busy_and_a_queue_without_steps_is_idle_other(make_real_account, tmp_path):
    account, _ = make_real_account(LAB, RICH, RESEARCH, PLANET)
    states = _states(account, tmp_path)
    assert states[QueueKind.RESEARCH] is QueueState.BUSY
    assert states[QueueKind.BUILDING] is QueueState.BUSY
    assert states[QueueKind.SHIPYARD] is QueueState.IDLE_OTHER


def test_unaffordable_heads_are_idle_waiting_for_resources(make_real_account, tmp_path):
    account, _ = make_real_account(LAB, Resources(), RESEARCH, PLANET)
    states = _states(account, tmp_path)
    assert states[QueueKind.RESEARCH] is QueueState.IDLE_RESOURCES
    assert states[QueueKind.BUILDING] is QueueState.IDLE_RESOURCES

"""Stale-level protection: queues are read before levels, and an accepted order blocks repeats."""

import asyncio
import logging

from ogame_bot.domain.live_port import LiveGamePort
from ogame_bot.domain.path_runner import AccountRunner
from ogame_bot.domain.progress_store import JsonProgressRecorder
from ogame_bot.game import endpoints
from ogame_bot.game.contracts import ActionResult, Resources
from ogame_bot.game.errors import UnknownTechError
from tests.domain.test_domain_live_port import FIXTURES, PLANET_ID
from tests.domain.test_domain_runner_tick import LAB, PLANET, RESEARCH
from tests.fakes import FakeGameClient

RICH = Resources(metal=1_000_000, crystal=1_000_000, deuterium=1_000_000)
EXPIRY_SECONDS = 10_000.0


def _runner(account, tmp_path):
    return AccountRunner(account, JsonProgressRecorder(tmp_path / "progress.json"))


def _mine_orders(port):
    return [call for call in port.calls if call[1] == "metalMine"]


def test_refresh_reads_queues_before_any_level(make_real_account):
    account, port = make_real_account(LAB, RICH)
    events: list[str] = []
    queues, tech_states = port.queues, port.tech_states

    async def read_queues():
        events.append("queues")
        return await queues()

    async def read_levels(category):
        events.append("levels")
        return await tech_states(category)

    port.queues, port.tech_states = read_queues, read_levels
    asyncio.run(account.refresh())
    assert events[0] == "queues"


def test_a_job_finishing_before_the_queue_read_is_seen_in_the_levels(make_real_account):
    account, port = make_real_account({**LAB, "metalMine": 2}, RICH, RESEARCH, PLANET)
    queues = port.queues

    async def job_finishes_then_queue_is_read():
        port.levels["metalMine"] = 3
        return await queues()

    port.queues = job_finishes_then_queue_is_read
    asyncio.run(account.refresh())
    assert account.planet(1).buildings["metalMine"].level == 3


def test_accepted_order_blocks_a_repeat_until_the_level_advances(make_real_account, tmp_path):
    account, port = make_real_account(LAB, RICH, RESEARCH, PLANET)
    runner = _runner(account, tmp_path)
    asyncio.run(runner.advance(0.0))
    asyncio.run(runner.advance(60.0))  # stale: level still old, queue idle
    assert len(_mine_orders(port)) == 1
    port.levels["metalMine"] = 1  # the job finished and the level shows
    asyncio.run(runner.advance(120.0))
    assert len(_mine_orders(port)) == 2


def test_guard_expires_with_a_warning(make_real_account, tmp_path, caplog):
    account, port = make_real_account(LAB, RICH, RESEARCH, PLANET)
    runner = _runner(account, tmp_path)
    asyncio.run(runner.advance(0.0))
    with caplog.at_level(logging.WARNING):
        asyncio.run(runner.advance(EXPIRY_SECONDS))
    assert len(_mine_orders(port)) == 2
    assert "never showed" in caplog.text


def test_game_message_is_logged_for_accepted_and_refused_orders(
    make_real_account, tmp_path, caplog
):
    account, port = make_real_account(LAB, RICH, RESEARCH, PLANET)

    async def research(key):
        return ActionResult(ok=False, message="not enough crystal")

    async def build(key):
        return ActionResult(ok=True, message="queued by the game")

    port.research, port.build_building = research, build
    with caplog.at_level(logging.INFO):
        asyncio.run(_runner(account, tmp_path).advance(0.0))
    assert "not enough crystal" in caplog.text
    assert "queued by the game" in caplog.text


def test_unknown_tech_id_in_a_queue_is_logged(caplog):
    class UnknownCatalog:
        def resolve(self, ref):
            raise UnknownTechError(ref)

    html = (FIXTURES / "overview_active.html").read_text(encoding="utf-8")
    client = FakeGameClient().script("get_html", endpoints.COMPONENT_OVERVIEW, None, html)
    with caplog.at_level(logging.WARNING):
        jobs = asyncio.run(LiveGamePort(client, UnknownCatalog(), PLANET_ID).queues())
    assert jobs == ()
    assert "unknown tech id" in caplog.text

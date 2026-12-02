"""LiveGamePort over a fake client: queue mapping and unit-order routing."""

import asyncio
from pathlib import Path

import pytest

from ogame_bot.domain.live_port import LiveGamePort
from ogame_bot.game import endpoints
from ogame_bot.game.contracts import TechCategory
from ogame_bot.game.errors import UnknownTechError
from ogame_bot.planner.contracts import QueuedJob, QueueKind
from tests.fakes import FakeGameClient

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "game"
PLANET_ID = 77


def _overview(name: str) -> FakeGameClient:
    html = (FIXTURES / name).read_text(encoding="utf-8")
    return FakeGameClient().script("get_html", endpoints.COMPONENT_OVERVIEW, None, html)


def test_queues_map_every_box_to_a_job_under_the_port_planet(catalog):
    client = _overview("overview_active.html")
    jobs = asyncio.run(LiveGamePort(client, catalog, PLANET_ID).queues())
    assert jobs == (
        QueuedJob(QueueKind.BUILDING, PLANET_ID, catalog.resolve(2).key, 9, 3723),
        QueuedJob(QueueKind.RESEARCH, PLANET_ID, catalog.resolve(106).key, 2, 11),
        QueuedJob(QueueKind.SHIPYARD, PLANET_ID, catalog.resolve(202).key, 3, 393),
    )
    assert client.calls[0].planet_id == PLANET_ID


def test_idle_overview_has_no_jobs(catalog):
    client = _overview("overview_idle.html")
    assert asyncio.run(LiveGamePort(client, catalog, PLANET_ID).queues()) == ()


def test_build_units_refuses_an_item_that_is_not_a_ship_or_defense(catalog):
    port = LiveGamePort(FakeGameClient(), catalog, PLANET_ID)
    with pytest.raises(ValueError, match="not a ship or defense"):
        asyncio.run(port.build_units("metalMine", 3))


def test_details_resolve_the_item_key_to_the_catalog_tech(catalog):
    client = FakeGameClient().script(
        "get_json",
        endpoints.TECH_DETAILS.component,
        endpoints.TECH_DETAILS.action,
        {"content": {"technologydetails": "<div></div>"}},
    )
    port = LiveGamePort(client, catalog, PLANET_ID)
    details = asyncio.run(port.details("metalMine"))
    assert details.tech.category is TechCategory.BUILDING
    assert details.tech.key == "metalMine"


def test_queue_entry_with_an_unknown_tech_id_is_skipped(catalog):
    html = (FIXTURES / "overview_active.html").read_text(encoding="utf-8")
    known = catalog.resolve(2)

    class _Partial:
        def resolve(self, ref):
            if ref == 106:
                raise UnknownTechError("unknown technology 106")
            return catalog.resolve(ref)

    client = FakeGameClient().script("get_html", endpoints.COMPONENT_OVERVIEW, None, html)
    jobs = asyncio.run(LiveGamePort(client, _Partial(), PLANET_ID).queues())
    assert [j.queue for j in jobs] == [QueueKind.BUILDING, QueueKind.SHIPYARD]
    assert jobs[0].item == known.key

import asyncio
from pathlib import Path

import pytest

from ogame_bot.game import endpoints
from ogame_bot.game.contracts import FleetStatus, GameError, QueueEntry, Queues, TechStatus
from ogame_bot.game.fleet_status import get_fleet_status, parse_fleet_status
from ogame_bot.game.queues import get_queues, parse_duration_seconds, parse_queues
from ogame_bot.game.state import parse_tech_list
from tests.fakes import FakeGameClient

FIXTURES = Path(__file__).parent / "fixtures" / "game"


def _text(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_idle_boxes_give_no_entries():
    assert parse_queues(_text("overview_idle.html")) == Queues(None, None, None)


def test_active_boxes_give_target_level_list_id_and_countdown():
    queues = parse_queues(_text("overview_active.html"))
    assert queues.building == QueueEntry(2, 9, 9000001, 3723)  # PT1H2M3S
    assert queues.shipyard == QueueEntry(202, 3, None, 393)  # the TOTAL countdown, not per unit


def test_research_level_comes_from_the_cancel_text():
    # the visible span says 7; the cancel text says 2 and wins
    assert parse_queues(_text("overview_active.html")).research == QueueEntry(106, 2, 9000002, 11)


def test_missing_box_raises():
    html = _text("overview_active.html").replace("productionboxresearchcomponent", "x")
    with pytest.raises(GameError, match="productionboxresearchcomponent"):
        parse_queues(html)


@pytest.mark.parametrize(
    ("duration", "seconds"),
    [("PT1H2M3S", 3723), ("PT3M", 180), ("PT24S", 24), ("P1DT1H", 90000), ("PT2H", 7200)],
)
def test_iso_duration_to_seconds(duration, seconds):
    assert parse_duration_seconds(duration) == seconds


@pytest.mark.parametrize("bad", ["", "PT", "1m 21s", "PTxS"])
def test_unreadable_duration_raises(bad):
    with pytest.raises(GameError):
        parse_duration_seconds(bad)


def test_get_queues_reads_the_overview_page_of_the_planet():
    client = FakeGameClient().script(
        "get_html", endpoints.COMPONENT_OVERVIEW, None, _text("overview_idle.html")
    )
    assert asyncio.run(get_queues(client, planet_id=7)) == Queues(None, None, None)
    assert client.calls[0].planet_id == 7


def test_fleet_status_reads_slots_and_only_ships_present():
    assert parse_fleet_status(_text("fleetdispatch.html")) == FleetStatus(
        fleets_used=1,
        fleets_max=2,
        expeditions_used=0,
        expeditions_max=3,
        ships={202: 4, 210: 12},
    )


def test_fleet_status_missing_var_raises():
    with pytest.raises(GameError, match="maxExpeditionCount"):
        parse_fleet_status(_text("fleetdispatch.html").replace("maxExpeditionCount", "other"))


def test_get_fleet_status_reads_the_fleetdispatch_page():
    client = FakeGameClient().script(
        "get_html", endpoints.COMPONENT_FLEETDISPATCH, None, _text("fleetdispatch.html")
    )
    assert asyncio.run(get_fleet_status(client)).fleets_max == 2


def test_tech_list_keeps_an_active_item_with_its_current_level():
    html = (
        '<ul><li class="technology" data-technology="2" data-status="active" data-start="1">'
        '<span class="icon"><span class="targetlevel" data-value="9"> 9 </span>'
        '<span class="level" data-value="8"><span class="stockAmount">8</span></span>'
        "</span></li></ul>"
    )
    assert parse_tech_list(html) == {2: (8, TechStatus.IN_PROGRESS)}


def test_tech_list_unknown_status_is_not_silently_dropped():
    html = '<ul><li class="technology" data-technology="2" data-status="weird"></li></ul>'
    with pytest.raises(GameError, match="weird"):
        parse_tech_list(html)

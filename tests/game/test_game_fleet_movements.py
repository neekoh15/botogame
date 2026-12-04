"""The movement page parser, on a trimmed copy of the real page (three expedition fleets)."""

import asyncio
from pathlib import Path

import pytest

from ogame_bot.game.catalog import load_catalog
from ogame_bot.game.contracts import GameError, Mission
from ogame_bot.game.fleet_movements import get_fleet_movements, parse_fleet_movements
from tests.fakes import GET_HTML, FakeGameClient

HTML = (Path(__file__).parent.parent / "fixtures/game/movement_fleets.html").read_text("utf-8")
CATALOG = load_catalog()


def test_each_fleet_is_listed_once_with_its_ships_by_type():
    fleets = parse_fleet_movements(HTML, CATALOG)
    assert [f.fleet_id for f in fleets] == [1735244, 1737145, 1737948]
    assert fleets[0].ships == {
        "transporterSmall": 35,
        "transporterLarge": 18,
        "fighterLight": 1,
        "espionageProbe": 1,
    }
    assert fleets[2].ships["transporterSmall"] == 120
    assert "fighterHeavy" in fleets[2].ships


def test_return_flag_mission_and_coordinates():
    returning, outbound, _ = parse_fleet_movements(HTML, CATALOG)
    assert (returning.is_return, outbound.is_return) == (True, False)
    assert returning.mission is Mission.EXPEDITION
    origin = returning.origin
    assert (origin.galaxy, origin.system, origin.position) == (2, 77, 11)
    assert returning.target.position == 16


def test_shipment_resources_are_not_ships():
    fleets = parse_fleet_movements(HTML, CATALOG)
    assert not any({"metal", "crystal", "deuterium"} & set(f.ships) for f in fleets)


def test_a_page_without_fleets_is_an_empty_list():
    assert parse_fleet_movements('<div id="movement"></div>', CATALOG) == ()


def test_an_unknown_ship_name_fails_the_read_instead_of_undercounting():
    bad = HTML.replace("Large Cargo:", "Mystery Ship:", 1)
    with pytest.raises(GameError):
        parse_fleet_movements(bad, CATALOG)


def test_get_reads_the_movement_component_with_a_get():
    client = FakeGameClient().script(GET_HTML, "movement", None, HTML)
    fleets = asyncio.run(get_fleet_movements(client, CATALOG))
    assert len(fleets) == 3
    assert [c.component for c in client.calls] == ["movement"]

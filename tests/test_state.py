import asyncio
import json
import logging
import re
from pathlib import Path

import pytest

from ogame_bot.game import endpoints
from ogame_bot.game.contracts import (
    Coords,
    Cost,
    GameError,
    Mission,
    Tech,
    TechCategory,
    TechStatus,
)
from ogame_bot.game.state import (
    get_event_counts,
    get_fleet_events,
    get_resources,
    get_tech_details,
    get_tech_states,
    parse_tech_list,
)
from tests.fakes import FakeGameClient

FIXTURES = Path(__file__).parent / "fixtures" / "state"


def _text(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


class _Catalog:
    def __init__(self, techs: list[Tech]) -> None:
        self._techs = techs

    def by_category(self, category: TechCategory) -> list[Tech]:
        return [t for t in self._techs if t.category is category]


def _tech(tech_id: int, key: str, category: TechCategory, page: str) -> Tech:
    return Tech(tech_id, key, key, category, page)


METAL_MINE = _tech(1, "metalMine", TechCategory.BUILDING, "supplies")
SOLAR = _tech(4, "solarPlant", TechCategory.BUILDING, "supplies")
FUSION = _tech(12, "fusionPlant", TechCategory.BUILDING, "supplies")
LIGHT_FIGHTER = _tech(204, "fighterLight", TechCategory.SHIP, "shipyard")
HEAVY_FIGHTER = _tech(205, "fighterHeavy", TechCategory.SHIP, "shipyard")
CATALOG = _Catalog([METAL_MINE, SOLAR, FUSION, LIGHT_FIGHTER, HEAVY_FIGHTER])


def _details_client(html: str) -> FakeGameClient:
    return FakeGameClient().script(
        "get_json", "technologydetails", "getDetails", {"content": {"technologydetails": html}}
    )


def _events_client(html: str) -> FakeGameClient:
    return FakeGameClient().script(
        "get_json", "eventlist", "catchEvents", {"content": {"eventlist": html}}
    )


def test_resources_map_amounts_including_food_and_population():
    data = json.loads(_text("fetch_resources.json"))
    client = FakeGameClient().script("get_json", "resourcesbar", "fetchResources", data)
    res = asyncio.run(get_resources(client, planet_id=7))
    assert (res.metal, res.crystal, res.deuterium, res.energy) == (5431, 14181, 14540, 20)
    assert (res.food, res.population) == (10, 210)
    assert client.calls[0].planet_id == 7


def test_resources_without_food_or_population_stay_none():
    data = {"resources": {"metal": {"amount": 5}}}
    client = FakeGameClient().script("get_json", "resourcesbar", "fetchResources", data)
    res = asyncio.run(get_resources(client))
    assert (res.metal, res.food, res.population) == (5, None, None)


def test_tech_states_map_level_and_the_three_statuses():
    client = (
        FakeGameClient()
        .script("get_html", "supplies", None, _text("supplies.html"))
        .script("get_html", "facilities", None, "<ul></ul>")
    )
    states = asyncio.run(get_tech_states(client, CATALOG, TechCategory.BUILDING))
    assert [(s.tech.id, s.level_or_amount, s.status) for s in states] == [
        (1, 10, TechStatus.AVAILABLE),
        (4, 11, TechStatus.INSUFFICIENT_RESOURCES),
        (12, 0, TechStatus.REQUIREMENTS_NOT_MET),
    ]


def test_tech_states_skip_techs_missing_from_the_catalog_or_in_other_categories():
    # The shipyard page lists 202 (not in the catalog); a stray building row must be ignored.
    html = _text("shipyard.html") + _text("supplies.html")
    client = FakeGameClient().script("get_html", "shipyard", None, html)
    states = asyncio.run(get_tech_states(client, CATALOG, TechCategory.SHIP))
    assert [(s.tech.id, s.status) for s in states] == [
        (204, TechStatus.AVAILABLE),
        (205, TechStatus.REQUIREMENTS_NOT_MET),
    ]


def test_tech_details_give_cost_per_unit_and_max_buildable():
    client = _details_client(_text("details_204.html"))
    details = asyncio.run(get_tech_details(client, LIGHT_FIGHTER, planet_id=3))
    assert details.cost == Cost(metal=3000, crystal=1000)
    assert details.max_buildable == 1
    call = client.calls[0]
    assert call.data[endpoints.FIELD_TECHNOLOGY] == 204
    assert call.planet_id == 3


def test_tech_details_max_is_zero_without_the_amount_input():
    html = re.sub(r"<input.*?>", "", _text("details_401.html"), flags=re.S)
    details = asyncio.run(get_tech_details(_details_client(html), LIGHT_FIGHTER))
    assert details.cost == Cost(metal=2000)
    assert details.max_buildable == 0


def test_tech_details_max_is_zero_when_the_input_is_disabled():
    html = _text("details_401.html").replace('id="build_amount"', 'id="build_amount" disabled')
    details = asyncio.run(get_tech_details(_details_client(html), LIGHT_FIGHTER))
    assert details.max_buildable == 0


def test_event_counts_from_event_box():
    data = json.loads(_text("fetch_event_box.json")) | {"hostile": 2, "neutral": 1, "friendly": 3}
    client = FakeGameClient().script("get_json", "eventlist", "fetchEventBox", data)
    counts = asyncio.run(get_event_counts(client))
    assert (counts.hostile, counts.neutral, counts.friendly) == (2, 1, 3)


def test_fleet_events_parse_rows_and_skip_unparseable_ids():
    # Synthetic markup: the live capture had no fleets (see the fixture name).
    events = asyncio.run(get_fleet_events(_events_client(_text("event_list_synthetic.html"))))
    assert [e.fleet_id for e in events] == [9001, 9002, 9003]
    expedition, attack, back = events
    assert expedition.mission is Mission.EXPEDITION
    assert not expedition.hostile
    assert expedition.origin == Coords(1, 100, 5)
    assert expedition.target == Coords(1, 100, 16)
    assert expedition.arrival == 1796250000
    assert attack.hostile
    assert attack.mission is Mission.ATTACK
    assert back.is_return
    assert not back.hostile


def test_fleet_events_empty_list():
    html = '<table id="eventContent"><tbody></tbody></table>'
    assert asyncio.run(get_fleet_events(_events_client(html))) == []


def test_tech_details_without_content_raises_game_error_naming_the_endpoint():
    client = FakeGameClient().script("get_json", "technologydetails", "getDetails", {"content": {}})
    with pytest.raises(GameError, match="technologydetails/getDetails"):
        asyncio.run(get_tech_details(client, LIGHT_FIGHTER))


def test_fleet_events_without_eventlist_return_empty_and_warn(caplog):
    client = FakeGameClient().script("get_json", "eventlist", "catchEvents", {"status": "x"})
    with caplog.at_level(logging.WARNING):
        assert asyncio.run(get_fleet_events(client)) == []
    assert "eventlist" in caplog.text


def test_tech_list_skips_rows_with_unknown_status():
    html = (
        '<ul><li class="technology" data-technology="1" data-status="on"></li>'
        '<li class="technology" data-technology="2" data-status="weird"></li></ul>'
    )
    assert list(parse_tech_list(html)) == [1]

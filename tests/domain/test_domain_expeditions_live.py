"""LiveFleetPort over a fake game client: reads the page and sends an expedition order."""

import asyncio

from ogame_bot.domain.expeditions import ExpeditionPolicy
from ogame_bot.domain.live_fleet import LiveFleetPort
from ogame_bot.game import endpoints as ep
from ogame_bot.game.catalog import load_catalog
from ogame_bot.game.contracts import Coords, Mission
from tests.fakes import GET_HTML, POST_ACTION, FakeGameClient

CATALOG = load_catalog()
PLANET_ID = 33681958
LARGE = CATALOG.resolve("transporterLarge").id
TARGET = Coords(2, 77, 16)

PAGE = """
<script>
var fleetCount = 1; var maxFleetCount = 4;
var expeditionCount = 0; var maxExpeditionCount = 3;
var shipsOnPlanet = [{"id": 203, "number": 12}, {"id": 219, "number": 0}];
var MAX_GALAXY = 6; var MAX_SYSTEM = 499; var DONUT_GALAXY = 1; var DONUT_SYSTEM = 1;
var SPEEDFAKTOR_FLEET_PEACEFUL = 4; var SPEEDFAKTOR_FLEET_WAR = 3;
var SPEEDFAKTOR_FLEET_HOLDING = 3; var SPEED_FLEET_MOON_DESTRUCTION = 310;
var shipsData = {"203": {"fuelConsumption": 50, "speed": 9000}};
var currentPlanet = {"galaxy": 2, "system": 77, "position": 8, "type": 1};
var deuteriumOnPlanet = 5000; var emptySystems = 0; var inactiveSystems = 0;
</script>
"""


def _client(missions: dict[str, bool]) -> FakeGameClient:
    check = {"status": "success", "orders": missions, "targetInhabited": False}
    return (
        FakeGameClient()
        .script(GET_HTML, ep.COMPONENT_FLEETDISPATCH, None, PAGE)
        .script(POST_ACTION, "fleetdispatch", "checkTarget", check)
        .script(POST_ACTION, "fleetdispatch", "sendFleet", {"success": True})
    )


def test_fleet_status_reads_the_planet_page() -> None:
    client = _client({})
    status = asyncio.run(LiveFleetPort(client, CATALOG, PLANET_ID).fleet_status())
    assert (status.expeditions_max, status.fleets_used) == (3, 1)
    assert dict(status.ships) == {LARGE: 12}
    assert client.calls[0].planet_id == PLANET_ID


def test_send_expedition_checks_the_target_then_sends_the_mission() -> None:
    client = _client({str(int(Mission.EXPEDITION)): True})
    port = LiveFleetPort(client, CATALOG, PLANET_ID)
    result = asyncio.run(port.send_expedition({LARGE: 5}, TARGET, ExpeditionPolicy()))
    assert result.ok
    send = client.calls_to(POST_ACTION, "fleetdispatch", "sendFleet")[0]
    assert send.data["mission"] == int(Mission.EXPEDITION)
    assert send.data["am203"] == 5
    assert send.data["position"] == 16
    assert send.data["holdingtime"] == 1


def test_send_expedition_is_refused_when_the_game_does_not_offer_it() -> None:
    client = _client({})
    port = LiveFleetPort(client, CATALOG, PLANET_ID)
    result = asyncio.run(port.send_expedition({LARGE: 5}, TARGET, ExpeditionPolicy()))
    assert not result.ok
    assert client.calls_to(POST_ACTION, "fleetdispatch", "sendFleet") == []

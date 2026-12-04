"""Fleet dispatch: target check, send form, recall."""

import asyncio
from pathlib import Path
from typing import Any

import pytest

from ogame_bot.game import endpoints as ep
from ogame_bot.game.contracts import (
    Coords,
    FleetOrder,
    GameActionError,
    Mission,
    Resources,
    Tech,
    TechCategory,
    UnknownTechError,
)
from ogame_bot.game.fleet import check_target, recall_fleet, send_fleet
from ogame_bot.game.fuel import INSUFFICIENT_FUEL
from tests.fakes import GET_HTML, POST_ACTION, FakeGameClient

PAGE = (Path(__file__).parent / "fixtures" / "game" / "fleetdispatch.html").read_text("utf-8")
SMALL_CARGO = 202
METAL_MINE = 1
TARGET = Coords(2, 77, 11)


class FakeCatalog:
    def __init__(self) -> None:
        cargo = Tech(SMALL_CARGO, "transporterSmall", "Small Cargo", TechCategory.SHIP, "shipyard")
        mine = Tech(METAL_MINE, "metalMine", "Metal Mine", TechCategory.BUILDING, "supplies")
        colony = Tech(208, "colonyShip", "Colony Ship", TechCategory.SHIP, "shipyard")
        recycler = Tech(209, "recycler", "Recycler", TechCategory.SHIP, "shipyard")
        extra = [
            Tech(203, "transporterLarge", "Large Cargo", TechCategory.SHIP, "shipyard"),
            Tech(204, "fighterLight", "Light Fighter", TechCategory.SHIP, "shipyard"),
            Tech(210, "espionageProbe", "Espionage Probe", TechCategory.SHIP, "shipyard"),
        ]
        self._techs = {t.id: t for t in (cargo, mine, colony, recycler, *extra)}
        self._by_key = {t.key: t for t in self._techs.values()}

    def resolve(self, ref: str | int) -> Tech:
        try:
            if isinstance(ref, str) and not ref.isdecimal():
                return self._by_key[ref]
            return self._techs[int(ref)]
        except KeyError:
            raise UnknownTechError(str(ref)) from None

    def by_category(self, category: TechCategory) -> list[Tech]:
        return [t for t in self._techs.values() if t.category is category]

    def all(self) -> list[Tech]:
        return list(self._techs.values())


def _client(orders: object, deuterium: int = 324) -> FakeGameClient:
    check = {
        "status": "success",
        "orders": orders,
        "targetInhabited": True,
        "targetPlayerName": "Bob",
        "targetIsStrong": False,
        "targetIsOutlaw": True,
    }
    return (
        FakeGameClient()
        .script(GET_HTML, "fleetdispatch", None, PAGE.replace("= 324;", f"= {deuterium};"))
        .script(POST_ACTION, "fleetdispatch", "checkTarget", check)
        .script(POST_ACTION, "fleetdispatch", "sendFleet", {"success": True, "redirectUrl": "x"})
        .script(POST_ACTION, "movement", "recallFleet", {"success": True})
    )


def _order(**kw: Any) -> FleetOrder:
    args = {"ships": {SMALL_CARGO: 3}, "target": TARGET, "mission": Mission.TRANSPORT}
    return FleetOrder(**{**args, **kw})


def test_check_target_posts_form_and_parses_missions() -> None:
    client = _client({"3": True, "1": False, "6": True, "99": True})
    check = asyncio.run(check_target(client, FakeCatalog(), TARGET, {SMALL_CARGO: 3}, planet_id=7))

    call = client.calls_to(POST_ACTION, "fleetdispatch", "checkTarget")[0]
    expected = {"galaxy": 2, "system": 77, "position": 11, "type": 1, "union": 0, "am202": 3}
    assert call.data == expected
    assert call.planet_id == 7
    assert check.missions == (Mission.TRANSPORT, Mission.ESPIONAGE)
    assert (check.inhabited, check.player_name, check.is_outlaw) == (True, "Bob", True)


def test_check_target_reads_list_orders_by_index() -> None:
    client = _client([False, True, False, True])
    check = asyncio.run(check_target(client, FakeCatalog(), TARGET, {SMALL_CARGO: 1}))
    assert check.missions == (Mission.ATTACK, Mission.TRANSPORT)


def test_check_target_flags_colony_ship_and_recycler() -> None:
    client = _client({})
    asyncio.run(check_target(client, FakeCatalog(), TARGET, {208: 1, 209: 2}))
    data = client.calls_to(POST_ACTION, "fleetdispatch", "checkTarget")[0].data
    assert (data["cs"], data["recycler"]) == (1, 1)


def test_send_fleet_holdingtime_only_for_holding_missions() -> None:
    client = _client({"3": True})
    asyncio.run(send_fleet(client, FakeCatalog(), _order(holding_hours=4), planet_id=None))
    form = client.calls_to(POST_ACTION, "fleetdispatch", "sendFleet")[0].data
    assert form["holdingtime"] == 0


def test_send_fleet_builds_full_form() -> None:
    client = _client({"15": True})
    order = _order(
        mission=Mission.EXPEDITION,
        holding_hours=2,
        speed=50,
        cargo=Resources(metal=10, crystal=20, deuterium=30, food=5),
        target=Coords(2, 77, 16),
    )
    result = asyncio.run(send_fleet(client, FakeCatalog(), order, planet_id=7))

    assert result.ok
    form = client.calls_to(POST_ACTION, "fleetdispatch", "sendFleet")[0].data
    assert form == {
        "am202": 3, "galaxy": 2, "system": 77, "position": 16, "type": 1,
        "metal": 10, "crystal": 20, "deuterium": 30, "food": 5,
        "prioMetal": 2, "prioCrystal": 3, "prioDeuterium": 4, "prioFood": 1,
        "mission": 15, "speed": 50, "retreatAfterDefenderRetreat": 0, "lootFoodOnAttack": 0,
        "union": 0, "holdingtime": 2,
    }  # fmt: skip
    assert ep.FIELD_FORCE not in form


def test_send_fleet_omits_food_when_unset_and_sends_union() -> None:
    client = _client({"2": True})
    order = _order(mission=Mission.UNION_ATTACK, union_id=9)
    asyncio.run(send_fleet(client, FakeCatalog(), order, planet_id=None))

    form = client.calls_to(POST_ACTION, "fleetdispatch", "sendFleet")[0].data
    assert "food" not in form
    assert form["union"] == 9


def test_send_fleet_refuses_unavailable_mission_without_sending() -> None:
    client = _client({"6": True})
    result = asyncio.run(send_fleet(client, FakeCatalog(), _order(), planet_id=None))

    assert not result.ok
    assert client.calls_to(POST_ACTION, "fleetdispatch", "sendFleet") == []


def test_send_fleet_refuses_invalid_target_without_sending() -> None:
    client = (
        FakeGameClient()
        .script(GET_HTML, "fleetdispatch", None, PAGE)
        .script(POST_ACTION, "fleetdispatch", "checkTarget", GameActionError("invalid target"))
    )
    result = asyncio.run(send_fleet(client, FakeCatalog(), _order(), planet_id=None))

    assert not result.ok
    assert result.message == "invalid target"
    assert client.calls_to(POST_ACTION, "fleetdispatch", "sendFleet") == []


def test_send_fleet_refuses_when_deuterium_does_not_cover_the_fuel() -> None:
    client = _client({"15": True}, deuterium=258)
    ships = {SMALL_CARGO: 35, 203: 18, 204: 1, 210: 1}
    order = _order(
        ships=ships, mission=Mission.EXPEDITION, holding_hours=1, target=Coords(2, 77, 16)
    )
    result = asyncio.run(send_fleet(client, FakeCatalog(), order, planet_id=None))

    assert not result.ok
    assert result.raw == {"error": INSUFFICIENT_FUEL, "needed": 259, "available": 258}
    assert client.calls_to(POST_ACTION, "fleetdispatch", "sendFleet") == []


def test_send_fleet_sends_when_deuterium_just_covers_the_fuel() -> None:
    client = _client({"15": True}, deuterium=259)
    ships = {SMALL_CARGO: 35, 203: 18, 204: 1, 210: 1}
    order = _order(
        ships=ships, mission=Mission.EXPEDITION, holding_hours=1, target=Coords(2, 77, 16)
    )
    assert asyncio.run(send_fleet(client, FakeCatalog(), order, planet_id=None)).ok


def test_send_fleet_rejects_non_ship_before_any_request() -> None:
    client = _client({"3": True})
    with pytest.raises(ValueError):
        asyncio.run(
            send_fleet(client, FakeCatalog(), _order(ships={METAL_MINE: 1}), planet_id=None)
        )
    assert client.calls == []


def test_recall_fleet_posts_fleet_id() -> None:
    client = _client({})
    result = asyncio.run(recall_fleet(client, 4242, planet_id=None))

    assert result.ok
    assert client.calls_to(POST_ACTION, "movement", "recallFleet")[0].data == {"fleetId": 4242}


def test_send_fleet_reads_the_page_before_check_target_so_send_keeps_its_token() -> None:
    client = _client({"3": True})
    assert asyncio.run(send_fleet(client, FakeCatalog(), _order(), planet_id=None)).ok
    order = [(c.method, c.action) for c in client.calls]
    assert order == [
        (GET_HTML, None),
        (POST_ACTION, "checkTarget"),
        (POST_ACTION, "sendFleet"),
    ]

"""plan_expeditions with fleet totals: every expedition gets the same share of each type."""

import asyncio

from ogame_bot.domain.expeditions import ExpeditionDispatcher, ExpeditionPolicy, plan_expeditions
from ogame_bot.domain.fleet_census import FleetCensus
from ogame_bot.game.catalog import load_catalog
from ogame_bot.game.contracts import ActionResult, Coords, FleetStatus

CATALOG = load_catalog()
POLICY = ExpeditionPolicy()
NAMES = {t.id: t.key for t in CATALOG.all()}
TOTALS = {"transporterSmall": 191, "transporterLarge": 67}


def _id(key: str) -> int:
    return CATALOG.resolve(key).id


def _plans(docked: dict[str, int], used: int, totals: dict[str, int] | None) -> list[dict]:
    status = FleetStatus(used, 10, used, 3, {_id(k): n for k, n in docked.items()})
    by_id = {_id(k): n for k, n in totals.items()} if totals is not None else None
    plans = plan_expeditions(status, POLICY, CATALOG, by_id)
    return [{NAMES[s]: n for s, n in p.ships.items()} for p in plans]


def test_one_free_slot_sends_the_share_and_keeps_the_rest_docked() -> None:
    # share = ceil(191 / 3) = 64 small, ceil(67 / 3) = 23 large; the other 76 small stay
    (plan,) = _plans({"transporterSmall": 140, "transporterLarge": 30}, 2, TOTALS)
    assert plan["transporterSmall"] == 64
    assert plan["transporterLarge"] == 23


def test_docked_below_the_share_sends_all_that_is_docked() -> None:
    (plan,) = _plans({"transporterSmall": 10, "transporterLarge": 5}, 2, TOTALS)
    assert (plan["transporterSmall"], plan["transporterLarge"]) == (10, 5)


def test_several_free_slots_each_get_the_share() -> None:
    docked = {"transporterSmall": 191, "transporterLarge": 67}
    plans = _plans(docked, 0, TOTALS)
    assert [p["transporterSmall"] for p in plans] == [64, 64, 63]
    assert [p["transporterLarge"] for p in plans] == [23, 23, 21]


def test_unknown_in_flight_splits_the_docked_ships_as_before() -> None:
    docked = {"transporterSmall": 90, "transporterLarge": 9}
    plans = _plans(docked, 0, None)
    assert [p["transporterSmall"] for p in plans] == [30, 30, 30]
    (last,) = _plans(docked, 2, None)
    assert last["transporterSmall"] == 90  # the only free slot takes everything docked


def test_extra_explorers_are_split_by_the_same_share() -> None:
    docked = {"explorer": 6, "transporterSmall": 3}
    plans = _plans(docked, 1, {"explorer": 6, "transporterSmall": 3})
    assert [p["explorer"] for p in plans] == [2, 2]


def test_one_explorer_each_plus_combat_and_probe_are_kept() -> None:
    docked = {"explorer": 3, "fighterHeavy": 3, "espionageProbe": 3, "transporterSmall": 30}
    plans = _plans(docked, 0, {**docked})
    for plan in plans:
        assert (plan["explorer"], plan["fighterHeavy"], plan["espionageProbe"]) == (1, 1, 1)


def test_no_expedition_leaves_without_cargo_or_an_explorer() -> None:
    assert _plans({"fighterHeavy": 5, "espionageProbe": 5}, 0, TOTALS) == []


def test_single_slot_regime_still_sends_everything_that_flies() -> None:
    status = FleetStatus(0, 10, 0, 1, {_id("transporterSmall"): 50, _id("fighterHeavy"): 2})
    totals = {_id("transporterSmall"): 500}
    (plan,) = plan_expeditions(status, POLICY, CATALOG, totals)
    assert plan.ships[_id("transporterSmall")] == 50
    assert plan.ships[_id("fighterHeavy")] == 2


class _Port:
    def __init__(self, status: FleetStatus) -> None:
        self._status = status
        self.sent: list[dict[int, int]] = []

    async def fleet_status(self) -> FleetStatus:
        return self._status

    async def send_expedition(self, ships, target_coords, policy) -> ActionResult:
        self.sent.append(dict(ships))
        return ActionResult(ok=True)


def _advance(census: FleetCensus | None) -> list[dict[int, int]]:
    status = FleetStatus(2, 10, 2, 3, {_id("transporterSmall"): 140})
    port = _Port(status)
    dispatcher = ExpeditionDispatcher(
        port, POLICY, Coords(2, 77, 8), CATALOG, census=lambda: census
    )
    asyncio.run(dispatcher.advance())
    return port.sent


def test_dispatcher_uses_the_census_totals_only_when_in_flight_is_known() -> None:
    known = FleetCensus({1: {"transporterSmall": 140}}, {"transporterSmall": 51})
    (sent,) = _advance(known)
    assert sent[_id("transporterSmall")] == 64
    unknown = FleetCensus({1: {"transporterSmall": 140}}, None)
    (sent,) = _advance(unknown)
    assert sent[_id("transporterSmall")] == 140
    (sent,) = _advance(None)
    assert sent[_id("transporterSmall")] == 140

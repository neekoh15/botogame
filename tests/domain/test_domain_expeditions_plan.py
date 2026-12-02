"""plan_expeditions: slot arithmetic, single-slot regime, multi-slot composition and splits."""

import pytest

from ogame_bot.domain.expeditions import ExpeditionPolicy, free_slots, plan_expeditions
from ogame_bot.game.catalog import load_catalog
from ogame_bot.game.contracts import FleetStatus

CATALOG = load_catalog()
POLICY = ExpeditionPolicy()


def _id(key: str) -> int:
    return CATALOG.resolve(key).id


def _status(
    ships: dict[str, int],
    *,
    exp: tuple[int, int] = (0, 3),
    fleets: tuple[int, int] = (0, 10),
) -> FleetStatus:
    return FleetStatus(
        fleets_used=fleets[0],
        fleets_max=fleets[1],
        expeditions_used=exp[0],
        expeditions_max=exp[1],
        ships={_id(key): n for key, n in ships.items()},
    )


def _plans(status: FleetStatus) -> list[dict[str, int]]:
    names = {t.id: t.key for t in CATALOG.all()}
    plans = plan_expeditions(status, POLICY, CATALOG)
    return [{names[s]: n for s, n in p.ships.items()} for p in plans]


def test_free_slots_is_bound_by_the_tighter_limit() -> None:
    assert free_slots(_status({}, exp=(1, 4), fleets=(0, 10))) == 3
    assert free_slots(_status({}, exp=(0, 4), fleets=(8, 10))) == 2


def test_nothing_is_planned_without_free_slots() -> None:
    ships = {"transporterLarge": 10, "explorer": 2}
    assert _plans(_status(ships, exp=(3, 3))) == []
    assert _plans(_status(ships, exp=(0, 3), fleets=(10, 10))) == []


def test_single_slot_sends_everything_that_flies_except_excluded() -> None:
    ships = {
        "transporterLarge": 5,
        "reaper": 2,
        "espionageProbe": 4,
        "recycler": 3,
        "colonyShip": 1,
        "solarSatellite": 9,
        "resbuggy": 7,
        "deathstar": 1,
    }
    assert _plans(_status(ships, exp=(0, 1))) == [
        {"transporterLarge": 5, "reaper": 2, "espionageProbe": 4}
    ]


def test_single_slot_with_only_excluded_ships_sends_nothing() -> None:
    assert _plans(_status({"deathstar": 1, "recycler": 2}, exp=(0, 1))) == []


def test_multi_slot_takes_explorer_best_combat_and_one_probe() -> None:
    ships = {
        "explorer": 1,
        "reaper": 2,
        "destroyer": 5,
        "cruiser": 9,
        "espionageProbe": 6,
        "recycler": 2,
        "colonyShip": 1,
        "transporterSmall": 4,
    }
    assert _plans(_status(ships, exp=(0, 2))) == [
        {"explorer": 1, "reaper": 1, "espionageProbe": 1, "transporterSmall": 2},
        {"reaper": 1, "espionageProbe": 1, "transporterSmall": 2},
    ]


def test_cargo_is_split_evenly_over_remaining_slots() -> None:
    plans = _plans(_status({"transporterLarge": 90}, exp=(0, 3)))
    assert [p["transporterLarge"] for p in plans] == [30, 30, 30]


def test_uneven_cargo_leaves_the_remainder_to_the_last_slot() -> None:
    plans = _plans(_status({"transporterLarge": 10}, exp=(0, 3)))
    assert [p["transporterLarge"] for p in plans] == [3, 3, 4]


def test_each_cargo_type_is_split_separately() -> None:
    plans = _plans(_status({"transporterLarge": 4, "transporterSmall": 9}, exp=(0, 2)))
    assert plans == [
        {"transporterLarge": 2, "transporterSmall": 4},
        {"transporterLarge": 2, "transporterSmall": 5},
    ]


def test_extra_explorers_are_shared_after_the_mandatory_one() -> None:
    plans = _plans(_status({"explorer": 7}, exp=(0, 3)))
    # slot 1: 1 + (6 // 3) = 3; slot 2: 1 + (3 // 2) = 2; slot 3: the last takes the 2 left
    assert [p["explorer"] for p in plans] == [3, 2, 2]


def test_no_expedition_without_cargo_or_explorer() -> None:
    assert _plans(_status({"reaper": 3, "espionageProbe": 3}, exp=(0, 3))) == []


def test_stops_when_ships_run_out_before_slots_do() -> None:
    plans = _plans(_status({"explorer": 1, "reaper": 5}, exp=(0, 3)))
    assert plans == [{"explorer": 1, "reaper": 1}]


@pytest.mark.parametrize("fleets", [(0, 2), (0, 10)])
def test_fleet_slots_cap_the_number_of_plans(fleets: tuple[int, int]) -> None:
    plans = _plans(_status({"transporterSmall": 30}, exp=(0, 5), fleets=fleets))
    assert len(plans) == min(5, fleets[1])


def test_single_slot_is_decided_by_effective_capacity() -> None:
    ships = {"transporterLarge": 6, "reaper": 2}
    one = _plans(_status(ships, exp=(0, 3), fleets=(0, 1)))
    assert one == [{"transporterLarge": 6, "reaper": 2}]
    two = _plans(_status(ships, exp=(0, 3), fleets=(0, 2)))
    assert two == [
        {"transporterLarge": 3, "reaper": 1},
        {"transporterLarge": 3, "reaper": 1},
    ]


def test_single_slot_without_cargo_or_explorer_sends_nothing() -> None:
    assert _plans(_status({"reaper": 3, "espionageProbe": 2}, exp=(0, 1))) == []


def test_scarce_cargo_still_fills_as_many_slots_as_there_are_cargos() -> None:
    plans = _plans(_status({"transporterLarge": 2}, exp=(0, 3)))
    assert plans == [{"transporterLarge": 1}, {"transporterLarge": 1}]

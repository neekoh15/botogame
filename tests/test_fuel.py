"""Fuel formula against values worked out by running the game's own FleetHelper JS (node)."""

from dataclasses import replace
from pathlib import Path

import pytest

from ogame_bot.game.contracts import Coords, FleetOrder, GameError, Mission
from ogame_bot.game.fuel import FleetDispatchData, fleet_fuel
from ogame_bot.game.fuel_page import parse_fleet_dispatch

PAGE = parse_fleet_dispatch(
    (Path(__file__).parent / "fixtures" / "game" / "fleetdispatch.html").read_text(encoding="utf-8")
)
SMALL, LARGE, LIGHT, PROBE = 202, 203, 204, 210
HOME = Coords(2, 77, 8)


def _fuel(page: FleetDispatchData, ships: dict[int, int], target: Coords, mission: Mission, **kw):
    return fleet_fuel(page, FleetOrder(ships=ships, target=target, mission=mission, **kw))


@pytest.mark.parametrize(
    ("ships", "target", "mission", "extra", "expected"),
    [
        # the live expedition: same system, position 16, 1 h holding
        (
            {LIGHT: 1, PROBE: 1, LARGE: 18, SMALL: 35},
            Coords(2, 77, 16),
            Mission.EXPEDITION,
            {"holding_hours": 1},
            259,
        ),
        ({SMALL: 10}, Coords(2, 77, 12), Mission.TRANSPORT, {}, 12),  # same system
        ({LARGE: 5, LIGHT: 2}, Coords(2, 80, 8), Mission.TRANSPORT, {}, 96),  # other system
        ({LARGE: 3}, Coords(5, 77, 8), Mission.DEPLOY, {}, 1029),  # other galaxy
        (
            {LARGE: 4, LIGHT: 2},
            Coords(2, 90, 3),
            Mission.HOLD,
            {"speed": 60, "holding_hours": 4},
            163,
        ),  # speed below 100% and holding hours
        (
            {LARGE: 4, SMALL: 3},
            Coords(2, 77, 16),
            Mission.EXPEDITION,
            {"speed": 30, "holding_hours": 3},
            80,
        ),
        ({LARGE: 4}, Coords(2, 90, 3), Mission.TRANSPORT, {"holding_hours": 4}, 90),  # no holding
        ({LARGE: 1}, Coords(2, 80, 3), Mission.DESTROY, {}, 6),  # speed capped, factor 1
        ({PROBE: 1}, Coords(2, 77, 16), Mission.EXPEDITION, {"holding_hours": 1}, 2),
        ({SMALL: 1}, HOME, Mission.TRANSPORT, {}, 1),  # same spot, the 1 deuterium floor
    ],
)
def test_fuel_matches_the_game_js(ships, target, mission, extra, expected) -> None:
    assert _fuel(PAGE, ships, target, mission, **extra) == expected


@pytest.mark.parametrize(
    ("origin", "target", "ships", "mission", "kw", "expected"),
    [
        # galaxy and system wrap around (donut)
        (Coords(1, 1, 1), Coords(6, 1, 1), {LARGE: 3}, Mission.DEPLOY, {}, 343),
        (Coords(2, 10, 1), Coords(2, 490, 1), {LIGHT: 10}, Mission.ATTACK, {"speed": 50}, 58),
    ],
)
def test_distance_wraps_around_the_donut(origin, target, ships, mission, kw, expected) -> None:
    page = replace(PAGE, origin=origin)
    assert _fuel(page, ships, target, mission, **kw) == expected


def test_a_ship_missing_from_the_page_is_an_error() -> None:
    with pytest.raises(GameError, match="shipsData"):
        _fuel(PAGE, {999: 1}, Coords(2, 77, 16), Mission.TRANSPORT)

import pytest

from ogame_bot.game.contracts import (
    Coords,
    Cost,
    FleetOrder,
    Mission,
    Resources,
    UniverseLimits,
)

TARGET = Coords(2, 77, 11)


@pytest.mark.parametrize("speed", [10, 50, 100])
def test_fleet_order_accepts_valid_speeds(speed):
    assert FleetOrder({202: 1}, TARGET, Mission.TRANSPORT, speed=speed).speed == speed


@pytest.mark.parametrize("speed", [0, 5, 15, 110, 200])
def test_fleet_order_rejects_invalid_speed(speed):
    with pytest.raises(ValueError):
        FleetOrder({202: 1}, TARGET, Mission.TRANSPORT, speed=speed)


@pytest.mark.parametrize("ships", [{}, {202: 0}, {202: -3}])
def test_fleet_order_rejects_empty_or_non_positive_ships(ships):
    with pytest.raises(ValueError):
        FleetOrder(ships, TARGET, Mission.TRANSPORT)


@pytest.mark.parametrize("args", [(0, 1, 1), (1, 0, 1), (1, 1, 0), (1, 1, 17)])
def test_coords_reject_out_of_range(args):
    with pytest.raises(ValueError):
        Coords(*args)


def test_universe_limits_bound_galaxy_and_system():
    limits = UniverseLimits(galaxies=6, systems=499)
    assert limits.contains(Coords(6, 499, 16))
    assert not limits.contains(Coords(7, 1, 1))
    assert not limits.contains(Coords(1, 500, 1))


def test_resources_cover_cost_ignores_energy():
    have = Resources(metal=100, crystal=50, deuterium=10, energy=-5)
    assert have.covers(Cost(100, 50, 10, energy=99))
    assert not have.covers(Cost(100, 51, 10))


def test_cost_times_scales_every_field():
    assert Cost(3, 2, 1, 4).times(5) == Cost(15, 10, 5, 20)


@pytest.mark.parametrize("mission", [Mission.HOLD, Mission.EXPEDITION])
def test_holding_missions_require_holding_hours(mission):
    with pytest.raises(ValueError):
        FleetOrder({202: 1}, TARGET, mission)
    with pytest.raises(ValueError):
        FleetOrder({202: 1}, TARGET, mission, holding_hours=0)
    assert FleetOrder({202: 1}, TARGET, mission, holding_hours=1).holding_hours == 1


def test_union_attack_requires_union_id():
    with pytest.raises(ValueError):
        FleetOrder({204: 1}, TARGET, Mission.UNION_ATTACK)
    assert FleetOrder({204: 1}, TARGET, Mission.UNION_ATTACK, union_id=9).union_id == 9

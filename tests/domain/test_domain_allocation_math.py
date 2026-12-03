"""Pure allocation math: find tiers, max find, per-ship capacity, ships under the cap."""

import pytest

from ogame_bot.domain.allocation import (
    AllocationConfig,
    base_cap,
    max_find_total,
    ship_capacity,
    ships_to_cap,
    surplus,
)
from ogame_bot.planner.contracts import Amounts


@pytest.mark.parametrize(
    ("score", "cap"),
    [(9_999, 40_000), (10_000, 500_000), (99_999_999, 4_200_000), (178_000_000, 5_000_000)],
)
def test_base_cap_tier_boundaries(score, cap):
    assert base_cap(score) == cap


def test_max_find_total_counts_crystal_and_deuterium_with_pathfinders_and_class():
    # 5M x 8 x 1.5 x 2 = 120M metal; crystal is half and deuterium a third of it
    assert max_find_total(AllocationConfig(), 8.0, 0.5, True) == pytest.approx(220_000_000)


def test_max_find_halves_without_a_pathfinder():
    config = AllocationConfig()
    with_pf = max_find_total(config, 8.0, 0.5, True)
    assert max_find_total(config, 8.0, 0.5, False) == pytest.approx(with_pf / 2)


def test_max_find_override_replaces_the_computed_metal():
    config = AllocationConfig(max_find_override=6_000)
    assert max_find_total(config, 8.0, 0.5, False) == pytest.approx(11_000)


def test_ship_capacity_gains_five_percent_per_hyperspace_level():
    assert [ship_capacity(5000, level) for level in (0, 1, 8)] == [5000, 5250, 7000]


@pytest.mark.parametrize(
    ("owned", "target", "ships"),
    [(0, 100, 3), (60, 100, 1), (99, 100, 0), (100, 100, 0), (150, 100, 0)],
)
def test_ships_to_cap_never_overshoots(owned, target, ships):
    assert ships_to_cap(owned, target, 30) == ships


def test_surplus_is_floored_at_zero_per_resource():
    assert surplus(Amounts(100, 5, 50), Amounts(30, 10, 0)) == Amounts(70, 0, 50)

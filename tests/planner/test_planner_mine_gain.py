"""mine_rate_increase: the extra income of one more mine level, read off the live rate."""

import pytest

from ogame_bot.game.models import Cost, TechCategory
from ogame_bot.planner.formulas.mine_gain import mine_rate_increase
from ogame_bot.planner.specs import (
    FormulaConstants,
    GameRules,
    ItemSpec,
    ProductionSpec,
    ResourceKind,
    UniverseParams,
)
from ogame_bot.planner.states import Amounts

METAL_MINE = ItemSpec(
    "metalMine",
    TechCategory.BUILDING,
    Cost(60, 15),
    production=ProductionSpec(ResourceKind.METAL, 30.0),
)
SOLAR = ItemSpec(
    "solarPlant",
    TechCategory.BUILDING,
    Cost(75, 30),
    production=ProductionSpec(ResourceKind.ENERGY, 20.0),
)
RULES = GameRules(FormulaConstants(), UniverseParams(economy_speed=2.0), {})
BASIC = 30.0 * 2.0 / 3600  # metal basic income per second at speed 2


def test_scales_the_mine_part_of_the_rate_only():
    rate = Amounts(BASIC + 10.0, 5.0, 1.0)
    gain = mine_rate_increase(RULES, METAL_MINE, 5, rate)
    assert gain == Amounts(pytest.approx(10.0 * (5 / 4 * 1.1 - 1)), 0.0, 0.0)


def test_level_one_gains_nothing():
    assert mine_rate_increase(RULES, METAL_MINE, 1, Amounts(BASIC + 3.0)) == Amounts()


def test_rate_below_basic_income_gains_nothing():
    assert mine_rate_increase(RULES, METAL_MINE, 5, Amounts(BASIC / 2)) == Amounts()


def test_item_that_is_not_a_mine_gains_nothing():
    assert mine_rate_increase(RULES, SOLAR, 5, Amounts(10.0)) == Amounts()

"""solar_rate_increase: production regained when a solar level lifts the mines' factor."""

import pytest

from ogame_bot.game.models import Cost, TechCategory
from ogame_bot.planner.formulas.solar_gain import EnergySupply, solar_rate_increase
from ogame_bot.planner.specs import (
    FormulaConstants,
    GameRules,
    ItemSpec,
    ProductionSpec,
    ResourceKind,
    UniverseParams,
)
from ogame_bot.planner.states import Amounts

SPEC = ItemSpec(
    "solarPlant",
    TechCategory.BUILDING,
    Cost(1, 1),
    production=ProductionSpec(ResourceKind.ENERGY, 20),
)
RULES = GameRules(FormulaConstants(), UniverseParams(), {"solarPlant": SPEC})
RATE = Amounts(10.0, 5.0, 1.0)


def test_short_energy_gains_part_of_the_mine_income():
    # level 12 -> 13 with balance -20: produced 20*12*1.1**12 = 753, used 773
    gain = solar_rate_increase(RULES, SPEC, 13, EnergySupply(-20), RATE)
    assert gain.metal > 0 and gain.crystal > 0 and gain.deuterium > 0


def test_the_factor_is_capped_at_one():
    # level 13 produces far more than the 773 used: f' = 1, ratio = 773 / 753
    gain = solar_rate_increase(RULES, SPEC, 13, EnergySupply(-20), Amounts(1e9, 0, 0))
    assert gain.metal == pytest.approx((1e9 - _basic()) * (773 / 753 - 1), rel=1e-2)


def _basic() -> float:
    return RULES.constants.basic_income_metal * RULES.universe.economy_speed / 3600


def test_no_gain_when_the_factor_is_already_one():
    assert solar_rate_increase(RULES, SPEC, 13, EnergySupply(0), RATE) == Amounts()
    assert solar_rate_increase(RULES, SPEC, 13, EnergySupply(50), RATE) == Amounts()


def test_other_sources_raise_the_factor_and_shrink_the_gain():
    # same used energy (773) either way; satellites make part of it, so f starts higher
    solar_only = solar_rate_increase(RULES, SPEC, 13, EnergySupply(-20), RATE)
    with_others = solar_rate_increase(RULES, SPEC, 13, EnergySupply(-20, other=300), RATE)
    assert 0 < with_others.metal < solar_only.metal


def test_no_other_sources_gives_the_solar_only_result():
    assert solar_rate_increase(RULES, SPEC, 13, EnergySupply(-20, 0), RATE) == (
        solar_rate_increase(RULES, SPEC, 13, EnergySupply(-20), RATE)
    )


def test_other_sources_alone_still_gain_nothing_at_balance_zero():
    assert solar_rate_increase(RULES, SPEC, 13, EnergySupply(0, other=500), RATE) == Amounts()

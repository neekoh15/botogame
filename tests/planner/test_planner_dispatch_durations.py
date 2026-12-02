"""Duration formulas against hand-computed values."""

import pytest

from ogame_bot.game.models import Cost, TechCategory
from ogame_bot.planner.errors import UnknownItemError
from ogame_bot.planner.formulas.durations import (
    MIN_DURATION_SECONDS,
    DurationContext,
    duration_seconds,
)
from ogame_bot.planner.specs import (
    FormulaConstants,
    GameRules,
    ItemSpec,
    PlayerClass,
    UniverseParams,
)


def _rules(economy_speed: float = 1.0, research_speed: float = 1.0) -> GameRules:
    items = {
        "mine": ItemSpec(
            "mine", TechCategory.BUILDING, Cost(60, 15), factor=1.5, early_level_discount=True
        ),
        "nanite": ItemSpec("nanite", TechCategory.BUILDING, Cost(1000, 500)),
        "tiny": ItemSpec("tiny", TechCategory.BUILDING, Cost(1, 0)),
        "tech": ItemSpec("tech", TechCategory.RESEARCH, Cost(800, 400), factor=2.0),
        "ship": ItemSpec("ship", TechCategory.SHIP, Cost(1500, 500)),
    }
    universe = UniverseParams(economy_speed=economy_speed, research_speed=research_speed)
    return GameRules(FormulaConstants(), universe, items)


def _ctx(player_class: PlayerClass = PlayerClass.GENERAL, **levels: int) -> DurationContext:
    return DurationContext(levels, player_class)


@pytest.mark.parametrize(
    ("level", "levels", "speed", "expected"),
    [
        (1, {}, 1.0, 30.0),  # 3600*75/(2500*3.5) = 30.86 -> floor 30
        (1, {"roboticsFactory": 2, "naniteFactory": 1}, 1.0, 5.0),  # 270000/52500 = 5.14 -> 5
        (1, {}, 4.0, 7.5),  # floor first, then divide by the speed
        (8, {}, 1.0, 1844.0),  # early discount clamps at 1: 3600*1281/2500 = 1844.6 -> 1844
    ],
)
def test_building_duration(level, levels, speed, expected):
    assert duration_seconds(_rules(speed), "mine", level, _ctx(**levels)) == expected


def test_building_without_early_flag_pays_full_divisor():
    # 3600*1500/2500 = 2160
    assert duration_seconds(_rules(), "nanite", 1, _ctx()) == 2160.0


def test_research_duration_has_no_floor_and_uses_lab_and_speed():
    # 3600*1200/(1000*4) = 1080; research speed 2 -> 540
    rules = _rules(research_speed=2.0)
    assert duration_seconds(rules, "tech", 1, _ctx(researchLaboratory=3)) == 540.0


def test_research_of_discoverer_is_shorter():
    ctx = _ctx(PlayerClass.DISCOVERER, researchLaboratory=3)
    assert duration_seconds(_rules(research_speed=2.0), "tech", 1, ctx) == pytest.approx(405.0)


def test_research_uses_research_speed_not_economy_speed():
    rules = _rules(economy_speed=10.0)
    assert duration_seconds(rules, "tech", 1, _ctx(researchLaboratory=3)) == 1080.0


def test_shipyard_batch_floors_per_unit_then_multiplies():
    # per unit 3600*2000/(2500*7) = 411.43 -> 411; batch of 3 = 1233
    assert duration_seconds(_rules(), "ship", 3, _ctx(shipyard=6)) == 1233.0


def test_shipyard_speed_is_inside_the_floor():
    # 3600*2000/(2500*7) = 411.43; /2 = 205.7 -> 205 per unit (floor-then-divide would give 205.5)
    assert duration_seconds(_rules(economy_speed=2.0), "ship", 2, _ctx(shipyard=6)) == 410.0


def test_shipyard_speed_and_nanite():
    # 3600*2000/(2500*3*2) = 480 per unit; economy speed 2 -> 240; x2 units
    rules = _rules(economy_speed=2.0)
    assert duration_seconds(rules, "ship", 2, _ctx(shipyard=2, naniteFactory=1)) == 480.0


def test_duration_never_below_minimum():
    assert duration_seconds(_rules(), "tiny", 1, _ctx()) == MIN_DURATION_SECONDS


def test_unknown_item_raises():
    with pytest.raises(UnknownItemError):
        duration_seconds(_rules(), "nope", 1, _ctx())

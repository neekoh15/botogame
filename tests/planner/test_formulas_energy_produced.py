"""energy_produced: the planet's total energy from plant, fusion and satellites."""

from ogame_bot.game.models import Cost, TechCategory
from ogame_bot.planner.formulas.energy import energy_produced
from ogame_bot.planner.specs import (
    FormulaConstants,
    GameRules,
    ItemSpec,
    ProductionSpec,
    ResourceKind,
    UniverseParams,
)


def _spec(key: str, category: TechCategory, **production: float | str) -> ItemSpec:
    energy = ProductionSpec(ResourceKind.ENERGY, **production)
    return ItemSpec(key, category, Cost(1, 1), production=energy)


RULES = GameRules(
    FormulaConstants(),
    UniverseParams(),
    {
        "solarPlant": _spec("solarPlant", TechCategory.BUILDING, base=20.0),
        "fusionPlant": _spec(
            "fusionPlant",
            TechCategory.BUILDING,
            base=30.0,
            growth=1.05,
            growth_tech="energyTechnology",
            growth_per_tech=0.01,
        ),
        "solarSatellite": _spec(
            "solarSatellite",
            TechCategory.SHIP, base=1.0, growth=1.0, temp_offset=140 / 6, temp_slope=1 / 6
        ),
    },
)


def test_solar_plant_alone():
    assert energy_produced(RULES, {"solarPlant": 12}, 40) == 753


def test_satellites_and_fusion_add_to_the_plant():
    levels = {"solarPlant": 12, "solarSatellite": 10, "fusionPlant": 5, "energyTechnology": 3}
    # satellite floor((40 + 140) / 6) = 30 each; fusion 30 * 5 * 1.08**5 = 220
    assert energy_produced(RULES, levels, 40) == 753 + 300 + 220


def test_nothing_built_produces_nothing():
    assert energy_produced(RULES, {}, 40) == 0

"""Storage level search and energy deltas."""

import pytest

from ogame_bot.game.models import Cost, TechCategory
from ogame_bot.planner.errors import UnknownItemError
from ogame_bot.planner.formulas.capacity import (
    storage_capacity_at,
    storage_key,
    storage_level_for,
)
from ogame_bot.planner.formulas.energy import energy_use_increase, satellite_energy
from ogame_bot.planner.specs import (
    FormulaConstants,
    GameRules,
    ItemSpec,
    ProductionSpec,
    ResourceKind,
    StorageSpec,
)

CONSTANTS = FormulaConstants()


def _item(
    production: ProductionSpec | None = None,
    storage: StorageSpec | None = None,
    key: str = "x",
) -> ItemSpec:
    return ItemSpec(
        key, TechCategory.BUILDING, Cost(0, 0, 0), production=production, storage=storage
    )


def test_storage_capacity_known_levels():
    assert storage_capacity_at(CONSTANTS, 0) == 10_000
    assert storage_capacity_at(CONSTANTS, 2) == 40_000


def test_storage_level_for_is_lowest_that_fits():
    level = storage_level_for(CONSTANTS, 60_000, 0, 10_000)
    assert storage_capacity_at(CONSTANTS, level) >= 60_000
    assert storage_capacity_at(CONSTANTS, level - 1) < 60_000


def test_storage_level_for_keeps_current_level_when_it_fits():
    assert storage_level_for(CONSTANTS, 5_000, 3, storage_capacity_at(CONSTANTS, 3)) == 3


def test_storage_level_for_scales_by_live_capacity():
    plain = storage_level_for(CONSTANTS, 100_000, 0, 10_000)
    doubled = storage_level_for(CONSTANTS, 100_000, 0, 20_000)
    assert doubled < plain


def test_storage_key_finds_item_by_resource():
    items = {
        "mine": _item(key="mine"),
        "cStore": _item(storage=StorageSpec(ResourceKind.CRYSTAL), key="cStore"),
    }
    rules = GameRules(CONSTANTS, None, items)  # type: ignore[arg-type]
    assert storage_key(rules, ResourceKind.CRYSTAL) == "cStore"
    with pytest.raises(UnknownItemError):
        storage_key(rules, ResourceKind.METAL)


def test_energy_use_increase_is_delta_of_floors():
    mine = _item(ProductionSpec(output=ResourceKind.METAL, base=30, energy_use_base=10))
    assert energy_use_increase(mine, 1) == 11
    assert energy_use_increase(mine, 2) == 24 - 11


def test_non_consumer_adds_zero():
    plant = _item(ProductionSpec(output=ResourceKind.ENERGY, base=20))
    assert energy_use_increase(plant, 5) == 0
    assert energy_use_increase(_item(), 5) == 0


@pytest.mark.parametrize(("temp", "expected"), [(40, 30), (-40, 16)])
def test_satellite_energy(temp, expected):
    sat = _item(
        ProductionSpec(
            output=ResourceKind.ENERGY,
            base=1.0,
            growth=1.0,
            temp_offset=140 / 6,
            temp_slope=1 / 6,
        )
    )
    assert satellite_energy(sat, temp) == expected
    assert satellite_energy(sat, temp + 60) > satellite_energy(sat, temp)

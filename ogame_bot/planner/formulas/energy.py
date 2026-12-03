"""Energy deltas: extra consumption of a mine level and the output of one solar satellite."""

import math
from collections.abc import Mapping

from ogame_bot.planner.specs import GameRules, ItemKey, ItemSpec, ResourceKind

_FLOAT_EPSILON = 1e-9
"""Guards floor() against products like 39.99999999 that should be 40."""


def _energy_use(spec: ItemSpec, level: int) -> int:
    production = spec.production
    if production is None or level <= 0:
        return 0
    return math.floor(production.energy_use_base * level * production.energy_use_growth**level)


def energy_use_increase(spec: ItemSpec, level: int) -> int:
    """Extra energy per hour drawn by going from `level - 1` to `level`.

    Each side is `floor(energy_use_base * L * energy_use_growth**L)`; an item that consumes
    no energy (or has no production spec) gives 0.
    """
    return _energy_use(spec, level) - _energy_use(spec, level - 1)


def satellite_energy(spec: ItemSpec, max_temp: int) -> int:
    """Energy of one solar satellite on a planet with `max_temp`: `floor((Tmax + 140) / 6)`.

    Read from the spec's `base`, `temp_offset` and `temp_slope`; 0 without a production spec.
    """
    production = spec.production
    if production is None:
        return 0
    per_unit = production.base * (production.temp_offset + production.temp_slope * max_temp)
    return max(0, math.floor(per_unit + _FLOAT_EPSILON))


def energy_output(spec: ItemSpec, level: int, tech_level: int = 0) -> int:
    """Energy per hour a building (solar plant, fusion plant) yields at `level`:
    `floor(base * L * growth**L)`, with `growth + growth_per_tech * tech_level` as the growth
    (the fusion plant's energy technology bonus); 0 at level 0 or without a production spec."""
    production = spec.production
    if production is None or level <= 0:
        return 0
    growth = production.growth + production.growth_per_tech * tech_level
    return math.floor(production.base * level * growth**level + _FLOAT_EPSILON)


def energy_produced(rules: GameRules, levels: Mapping[ItemKey, int], max_temp: int) -> int:
    """Total energy per hour a planet produces: every energy producer in the rules at its level
    or amount in `levels` (solar plant, fusion plant with its technology bonus, solar
    satellites by temperature). Class and officer bonuses are not applied."""
    total = 0
    for key, spec in rules.items.items():
        production = spec.production
        count = levels.get(key, 0)
        if production is None or production.output is not ResourceKind.ENERGY or count <= 0:
            continue
        if key == rules.constants.solar_satellite_key:
            total += satellite_energy(spec, max_temp) * count
        else:
            tech = levels.get(production.growth_tech, 0) if production.growth_tech else 0
            total += energy_output(spec, count, tech)
    return total

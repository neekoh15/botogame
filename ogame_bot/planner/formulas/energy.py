"""Energy deltas: extra consumption of a mine level and the output of one solar satellite."""

import math

from ogame_bot.planner.specs import ItemSpec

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


def energy_output(spec: ItemSpec, level: int) -> int:
    """Energy per hour a building (solar plant) yields at `level`: `floor(base * L * growth**L)`;
    0 at level 0 or without a production spec."""
    production = spec.production
    if production is None or level <= 0:
        return 0
    return math.floor(production.base * level * production.growth**level + _FLOAT_EPSILON)

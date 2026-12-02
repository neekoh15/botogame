"""Cost formulas of buildings, research and units."""

import math
from decimal import Decimal

from ogame_bot.planner.specs import ItemSpec, RoundMode
from ogame_bot.planner.states import Amounts

_HALF = Decimal("0.5")


def _round_component(value: Decimal, spec: ItemSpec) -> float:
    """Round one exact cost component to a multiple of `spec.round_to` per `spec.round_mode`."""
    steps = value / spec.round_to
    if spec.round_mode is RoundMode.NEAREST:
        steps += _HALF
    return float(math.floor(steps) * spec.round_to)


def cost_at(spec: ItemSpec, level: int) -> Amounts:
    """Cost of building/researching `spec` TO `level` (level >= 1).

    Each component is `base_cost * factor**(level - 1)`, rounded to a multiple of
    `spec.round_to` with `spec.round_mode` (FLOOR: `floor(x / round_to) * round_to`; NEAREST:
    nearest multiple, ties up). Deuterium and metal/crystal alike; energy is ignored. For a unit
    spec (factor 1.0) the level does not change the cost. ValueError when `level < 1`.
    """
    if level < 1:
        raise ValueError(f"{spec.key}: level must be >= 1, got {level}")
    # Decimal keeps 1.5**n exact, so a cost that is a whole number never floors one too low.
    growth = Decimal(str(spec.factor)) ** (level - 1)
    base = spec.base_cost
    return Amounts(
        _round_component(Decimal(base.metal) * growth, spec),
        _round_component(Decimal(base.crystal) * growth, spec),
        _round_component(Decimal(base.deuterium) * growth, spec),
    )


def units_cost(spec: ItemSpec, amount: int) -> Amounts:
    """Cost of `amount` units of a ship or defense: the unit cost (`cost_at(spec, 1)`) times
    `amount`. ValueError when `amount < 1`."""
    if amount < 1:
        raise ValueError(f"{spec.key}: amount must be >= 1, got {amount}")
    return cost_at(spec, 1).scale(amount)

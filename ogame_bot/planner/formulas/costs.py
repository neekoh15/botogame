"""Cost formulas of buildings, research and units."""

from ogame_bot.planner.specs import ItemSpec
from ogame_bot.planner.states import Amounts


def cost_at(spec: ItemSpec, level: int) -> Amounts:
    """Cost of building/researching `spec` TO `level` (level >= 1).

    Each component is `base_cost * factor**(level - 1)`, rounded to a multiple of
    `spec.round_to` with `spec.round_mode` (FLOOR: `floor(x / round_to) * round_to`; NEAREST:
    nearest multiple, ties up). Deuterium and metal/crystal alike; energy is ignored. For a unit
    spec (factor 1.0) the level does not change the cost. ValueError when `level < 1`.
    """
    raise NotImplementedError


def units_cost(spec: ItemSpec, amount: int) -> Amounts:
    """Cost of `amount` units of a ship or defense: the unit cost (`cost_at(spec, 1)`) times
    `amount`. ValueError when `amount < 1`."""
    raise NotImplementedError

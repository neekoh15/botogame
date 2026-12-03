"""Storage capacity of a planet."""

import math

from ogame_bot.planner.errors import UnknownItemError
from ogame_bot.planner.specs import FormulaConstants, GameRules, ItemKey, ResourceKind
from ogame_bot.planner.states import Amounts, PlanetState

_MAX_STORAGE_LEVEL = 200
"""Search bound for `storage_level_for`; capacity grows exponentially, so it is never reached."""


def storage_capacity_at(constants: FormulaConstants, level: int) -> int:
    """Capacity of one storage building at `level`:
    `storage_base * floor(storage_scale * exp(storage_exponent * level))` (10000 at level 0)."""
    growth = math.exp(constants.storage_exponent * level)
    return constants.storage_base * math.floor(constants.storage_scale * growth)


def storage_key(rules: GameRules, resource: ResourceKind) -> ItemKey:
    """Key of the storage building of `resource`; UnknownItemError when the rules have none."""
    for key, spec in rules.items.items():
        if spec.storage is not None and spec.storage.resource == resource:
            return key
    raise UnknownItemError(f"no storage item for {resource}")


def storage_level_for(
    constants: FormulaConstants, amount: int, level: int, live_capacity: int
) -> int:
    """Lowest level >= `level` whose capacity holds `amount`.

    Formula capacities are scaled by `live_capacity / storage_capacity_at(level)`, so universe
    multipliers read from the live capacity carry over to the higher levels.
    """
    scale = live_capacity / storage_capacity_at(constants, level)
    for candidate in range(level, _MAX_STORAGE_LEVEL + 1):
        if storage_capacity_at(constants, candidate) * scale >= amount:
            return candidate
    raise ValueError(f"no storage level up to {_MAX_STORAGE_LEVEL} fits {amount}")


def storage_capacity(rules: GameRules, planet: PlanetState) -> Amounts:
    """Per-resource capacity of `planet`'s storage at its current building levels.

    For each resource, the building whose `ItemSpec.storage.resource` matches gives
    `storage_base * floor(storage_scale * exp(storage_exponent * L))` (level 0 gives 10000 with
    the default constants). Energy is not stored. Production above capacity is lost, which is
    what `simulation.accumulation.advance` applies.
    """
    raise NotImplementedError

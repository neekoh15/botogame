"""Storage capacity of a planet."""

from ogame_bot.planner.specs import GameRules
from ogame_bot.planner.states import Amounts, PlanetState


def storage_capacity(rules: GameRules, planet: PlanetState) -> Amounts:
    """Per-resource capacity of `planet`'s storage at its current building levels.

    For each resource, the building whose `ItemSpec.storage.resource` matches gives
    `storage_base * floor(storage_scale * exp(storage_exponent * L))` (level 0 gives 10000 with
    the default constants). Energy is not stored. Production above capacity is lost, which is
    what `simulation.accumulation.advance` applies.
    """
    raise NotImplementedError

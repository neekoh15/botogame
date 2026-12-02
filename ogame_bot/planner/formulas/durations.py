"""Duration formulas of buildings, research and shipyard jobs."""

import math
from collections.abc import Mapping
from dataclasses import dataclass

from ogame_bot.planner.formulas.costs import cost_at, units_cost
from ogame_bot.planner.specs import GameRules, ItemKey, ItemSpec, PlayerClass
from ogame_bot.planner.states import Amounts, QueueKind, queue_of

_SECONDS_PER_HOUR = 3600.0

MIN_DURATION_SECONDS = 1.0
"""No job takes less than this, however cheap or fast."""


@dataclass(frozen=True)
class DurationContext:
    """What a duration depends on besides the item: the levels visible to the paying planet
    (`levels_of(account, planet)`; for research, those of the lab planet) and the player class."""

    levels: Mapping[ItemKey, int]
    player_class: PlayerClass


def duration_seconds(
    rules: GameRules, item: ItemKey, level_or_amount: int, context: DurationContext
) -> float:
    """Seconds the job takes: one level of a building/research, or a batch of units.

    Cost is `cost_at` / `units_cost`; M+C means metal plus crystal. Levels of robotics, nanite,
    shipyard and lab come from the `constants.*_key` names in `context.levels`; an absent key
    counts as 0.
    Building:  `floor(3600 * (M+C) / (building_duration_divisor * early * (1 + robotics) *
      2**nanite)) / economy_speed`: floor first, then divide by the speed. `early =
      max(early_discount_base - level * early_discount_per_level, 1)` with `level` the level
      being built, only for items flagged `early_level_discount` (nanite and the like are
      excluded by that flag alone), else 1.
    Research:  `3600 * (M+C) / (research_time_divisor * (1 + lab)) / research_speed`, no floor,
      times `1 - explorer_research_bonus` for the Discoverer class.
    Shipyard:  per unit `floor(3600 * (M+C) / (shipyard_duration_divisor * (1 + shipyard) *
      2**nanite) / economy_speed)` (the speed is inside the floor), times `level_or_amount`
      for the batch.
    Never below `MIN_DURATION_SECONDS`. UnknownItemError for an item not in the rules.
    """
    spec = rules.spec(item)
    queue = queue_of(spec.category)
    if queue is QueueKind.RESEARCH:
        seconds = _research_seconds(rules, spec, level_or_amount, context)
    elif queue is QueueKind.SHIPYARD:
        seconds = _shipyard_seconds(rules, spec, level_or_amount, context)
    else:
        seconds = _building_seconds(rules, spec, level_or_amount, context)
    return max(seconds, MIN_DURATION_SECONDS)


def _total(cost: Amounts) -> float:
    return cost.metal + cost.crystal


def _building_seconds(
    rules: GameRules, spec: ItemSpec, level: int, context: DurationContext
) -> float:
    consts = rules.constants
    early = 1.0
    if spec.early_level_discount:
        early = max(consts.early_discount_base - level * consts.early_discount_per_level, 1.0)
    robotics = context.levels.get(consts.robotics_key, 0)
    nanite = context.levels.get(consts.nanite_key, 0)
    divisor = consts.building_duration_divisor * early * (1 + robotics) * 2**nanite
    hours_in_seconds = _SECONDS_PER_HOUR * _total(cost_at(spec, level)) / divisor
    return math.floor(hours_in_seconds) / rules.universe.economy_speed


def _research_seconds(
    rules: GameRules, spec: ItemSpec, level: int, context: DurationContext
) -> float:
    consts = rules.constants
    lab = context.levels.get(consts.lab_key, 0)
    divisor = consts.research_time_divisor * (1 + lab)
    seconds = _SECONDS_PER_HOUR * _total(cost_at(spec, level)) / divisor
    seconds /= rules.universe.research_speed
    if context.player_class is PlayerClass.DISCOVERER:
        seconds *= 1 - rules.universe.explorer_research_bonus
    return seconds


def _shipyard_seconds(
    rules: GameRules, spec: ItemSpec, amount: int, context: DurationContext
) -> float:
    consts = rules.constants
    shipyard = context.levels.get(consts.shipyard_key, 0)
    nanite = context.levels.get(consts.nanite_key, 0)
    divisor = consts.shipyard_duration_divisor * (1 + shipyard) * 2**nanite
    per_unit = _SECONDS_PER_HOUR * _total(units_cost(spec, 1)) / divisor
    return math.floor(per_unit / rules.universe.economy_speed) * amount

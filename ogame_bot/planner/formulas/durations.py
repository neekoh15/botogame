"""Duration formulas of buildings, research and shipyard jobs."""

from collections.abc import Mapping
from dataclasses import dataclass

from ogame_bot.planner.specs import GameRules, ItemKey, PlayerClass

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
      2**nanite)) / economy_speed` (floor, then divide), times `level_or_amount` for the batch.
    Never below `MIN_DURATION_SECONDS`. UnknownItemError for an item not in the rules.
    """
    raise NotImplementedError

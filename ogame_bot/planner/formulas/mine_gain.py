"""Production gained by upgrading a mine, read off the live rate."""

from ogame_bot.planner.constants import STORED_RESOURCES
from ogame_bot.planner.specs import GameRules, ItemSpec, ResourceKind
from ogame_bot.planner.states import Amounts

SECONDS_PER_HOUR = 3600.0


def mine_rate_increase(rules: GameRules, spec: ItemSpec, level: int, rate: Amounts) -> Amounts:
    """Extra income per second of going from `level - 1` to `level` of the mine `spec`.

    The mine's share of the live `rate` (it minus the basic income) grows by
    `(L * g**L) / ((L - 1) * g**(L - 1)) - 1`. Level 1 and non-mine items gain nothing.
    """
    production = spec.production
    if production is None or level <= 1 or production.output not in STORED_RESOURCES:
        return Amounts()
    name = production.output.value
    growth = level / (level - 1) * production.growth
    return Amounts(**{name: mine_income(rules, rate, production.output) * (growth - 1)})


def mine_income(rules: GameRules, rate: Amounts, resource: ResourceKind) -> float:
    """The mines' share of the live `rate` of `resource`: it minus the basic income."""
    name = resource.value
    basic = getattr(rules.constants, f"basic_income_{name}")
    basic_per_second = basic * rules.universe.economy_speed / SECONDS_PER_HOUR
    return max(getattr(rate, name) - basic_per_second, 0.0)

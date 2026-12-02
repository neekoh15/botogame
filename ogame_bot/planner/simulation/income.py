"""Income models: how fast a planet gains resources."""

from ogame_bot.planner.specs import GameRules
from ogame_bot.planner.states import AccountState, Amounts, PlanetState


class MineIncome:
    """Income from mines and basic income, using `formulas.production`.

    Implements `IncomeSource`. Stateless.
    """

    def rate(self, rules: GameRules, planet: PlanetState, account: AccountState) -> Amounts:
        """`hourly_production(rules, planet, account)` divided by 3600: income per SECOND."""
        raise NotImplementedError

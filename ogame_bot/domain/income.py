"""Income sources for the live wiring."""

from ogame_bot.planner.contracts import AccountState, Amounts, GameRules, PlanetState


class NullIncome:
    """`IncomeSource` with a zero rate.

    The production formulas are not implemented yet and the runner does not project, so the
    live wiring injects this. Replace it when the projection lands.
    """

    def rate(self, rules: GameRules, planet: PlanetState, account: AccountState) -> Amounts:
        """Always zero per second."""
        return Amounts()

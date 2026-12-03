"""Production regained by a solar plant level while the planet's energy is short."""

from ogame_bot.planner.constants import STORED_RESOURCES
from ogame_bot.planner.formulas.energy import energy_output
from ogame_bot.planner.formulas.mine_gain import mine_income
from ogame_bot.planner.specs import GameRules, ItemSpec
from ogame_bot.planner.states import Amounts


def solar_rate_increase(
    rules: GameRules, spec: ItemSpec, level: int, balance: int, rate: Amounts
) -> Amounts:
    """Extra income per second of going from `level - 1` to `level` of the solar plant `spec`.

    Mines run at the production factor `f = produced / used` while the energy `balance` is
    negative (`used = produced - balance`, `produced` read from the plant alone). At the new
    level the factor is `f' = min(1, produced' / used)`, so the mines' share of the live `rate`
    grows by `f' / f - 1`. A balance of 0 or more, or a plant that produces nothing, gains 0.
    """
    produced = energy_output(spec, level - 1)
    if balance >= 0 or produced <= 0:
        return Amounts()
    used = produced - balance
    ratio = min(1.0, energy_output(spec, level) / used) / (produced / used) - 1
    return Amounts(**{r.value: mine_income(rules, rate, r) * ratio for r in STORED_RESOURCES})

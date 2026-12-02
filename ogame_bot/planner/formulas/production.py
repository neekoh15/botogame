"""Hourly production and energy balance of a planet, from the community formulas."""

from dataclasses import dataclass

from ogame_bot.planner.specs import GameRules
from ogame_bot.planner.states import AccountState, Amounts, PlanetState


@dataclass(frozen=True)
class EnergyBalance:
    """Energy produced and energy consumed by the planet (both per hour, as positive numbers)."""

    produced: float
    consumed: float


def energy_balance(rules: GameRules, planet: PlanetState, account: AccountState) -> EnergyBalance:
    """Energy of `planet` at its current levels.

    Produced: sum over its energy producers (solar plant, fusion reactor with the energy
    technology bonus in its growth, solar satellites by amount and temperature), each floored.
    Consumed: sum over its mines of `energy_use_base * L * energy_use_growth**L`, each floored,
    at 100% production. Class and officer bonuses are not applied in V1.
    """
    raise NotImplementedError


def productivity(balance: EnergyBalance) -> float:
    """Production factor in 0..1: `produced / consumed` capped at 1 (1.0 when nothing is
    consumed). Mine output is scaled by it."""
    raise NotImplementedError


def hourly_production(rules: GameRules, planet: PlanetState, account: AccountState) -> Amounts:
    """Resources per HOUR the planet's mines yield now, including basic income, speed and deficit.

    Per resource: `floor(base * L * growth**L * temp_factor * position_multiplier * S)` for the
    mine, scaled by `productivity(energy_balance(...))` and floored, plus the plasma technology
    row `floor(mine_output * plasma_level * plasma_bonus_per_level)`, plus the flat basic income
    (not scaled by productivity nor plasma). Multiplier rows are floored per row, then summed.
    S is `UniverseParams.economy_speed`. The deuterium burned by a fusion reactor is subtracted
    from the deuterium output. Never negative.
    """
    raise NotImplementedError

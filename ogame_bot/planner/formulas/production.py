"""Hourly production and energy balance of a planet, from the community formulas."""

from dataclasses import dataclass

from ogame_bot.planner.specs import GameRules
from ogame_bot.planner.states import AccountState, Amounts, PlanetState


@dataclass(frozen=True)
class EnergyBalance:
    """Energy produced and consumed by the planet, in units of energy (positive numbers)."""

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

    Rows, each UNROUNDED, per resource:
      mine:   `base * L * growth**L * temp_factor * position_multiplier * S * productivity`
              with `position_multiplier = 1 + position_bonus[resource].get(position, 0)`;
      plasma: `mine_row * plasma_level * plasma_bonus_per_level[resource]`, taken on the
              productivity-scaled mine row (the actual output);
      basic:  `basic_income_<resource> * S` (not scaled by productivity nor plasma).
    The total is the floor of the sum of the unrounded rows (formulas.md section 2). S is
    `UniverseParams.economy_speed`. Deuterium burned by a fusion reactor,
    `floor(fuel_base * L * 1.1**L * S)` per hour (it scales with S), is subtracted from the
    deuterium total. Never negative.
    """
    raise NotImplementedError

"""Static rules of the game: item specs, formula constants, universe and planet parameters.

Everything here is data. The formulas that read it live in `planner/formulas/`; a formula task
must not need new fields, so the specs carry every number the community formulas use.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum

from ogame_bot.game.models import Cost, TechCategory
from ogame_bot.planner.errors import UnknownItemError

ItemKey = str
"""Catalog `key` of an item (e.g. "metalMine"); the id used by every planner type."""

MIN_POSITION = 1
MAX_PLANET_POSITION = 15
"""Planets live in positions 1..15 (16 is expedition-only space)."""


class ResourceKind(StrEnum):
    """What a production spec yields."""

    METAL = "metal"
    CRYSTAL = "crystal"
    DEUTERIUM = "deuterium"
    ENERGY = "energy"


class RoundMode(StrEnum):
    """How a cost component is rounded to a multiple of `ItemSpec.round_to`."""

    FLOOR = "floor"
    NEAREST = "nearest"


class PlayerClass(StrEnum):
    """Account class; may modify production, storage or speed through the formulas."""

    COLLECTOR = "collector"
    GENERAL = "general"
    DISCOVERER = "discoverer"


@dataclass(frozen=True)
class ProductionSpec:
    """Hourly output (or energy use) of a building or a unit, per the community formulas.

    With n = level (building) or amount (unit):
        output/h = base * n * growth**n * (temp_offset + temp_slope * max_temperature)
    where `growth` becomes `growth + growth_per_tech * level(growth_tech)` when `growth_tech`
    is set (fusion plant: 1.05 + 0.01 * energy technology). Examples:
        metal mine      METAL      base 30, growth 1.1, energy_use_base 10
        crystal mine    CRYSTAL    base 20, growth 1.1, energy_use_base 10
        deuterium synth DEUTERIUM  base 10, growth 1.1, temp_offset 1.44, temp_slope -0.004,
                                   energy_use_base 20
        solar plant     ENERGY     base 20, growth 1.1
        fusion plant    ENERGY     base 30, growth 1.05, growth_tech "energyTechnology",
                                   growth_per_tech 0.01, fuel_base 10
        solar satellite ENERGY     base 1, growth 1.0, temp_offset 140/6, temp_slope 1/6
    Energy drawn per hour is `energy_use_base * n * energy_use_growth**n`; `fuel_base` is the
    deuterium/hour burned with the same shape (fusion plant).
    """

    output: ResourceKind
    base: float
    growth: float = 1.1
    temp_offset: float = 1.0
    temp_slope: float = 0.0
    growth_tech: ItemKey | None = None
    growth_per_tech: float = 0.0
    energy_use_base: float = 0.0
    energy_use_growth: float = 1.1
    fuel_base: float = 0.0


@dataclass(frozen=True)
class StorageSpec:
    """The item is a storage building of `resource`.

    Capacity at level L is `storage_base * floor(storage_scale * exp(storage_exponent * L))`
    using the constants of `FormulaConstants`.
    """

    resource: ResourceKind


@dataclass(frozen=True)
class ItemSpec:
    """Rules of one item (building, research, ship, defense).

    Cost of level L (L >= 1) is `base_cost * factor**(L-1)`, each component floored to a
    multiple of `round_to` using `round_mode` (FLOOR by default; 1 = plain floor). Astrophysics
    is expected to be NEAREST with round_to 100, pending live validation. Units use factor 1.0.
    `requires` maps an item key to the minimum level it must have; buildings are checked on the
    planet, research on the account. `early_level_discount` marks buildings
    whose duration uses the early-level reduction of `FormulaConstants`. `cargo` is the ship
    cargo capacity (0 for non-ships).
    """

    key: ItemKey
    category: TechCategory
    base_cost: Cost
    factor: float = 1.0
    round_to: int = 1
    round_mode: RoundMode = RoundMode.FLOOR
    requires: Mapping[ItemKey, int] = field(default_factory=dict)
    production: ProductionSpec | None = None
    storage: StorageSpec | None = None
    early_level_discount: bool = False
    cargo: int = 0

    def __post_init__(self) -> None:
        if not self.key:
            raise ValueError("item key must not be empty")
        if self.factor <= 0 or self.round_to < 1:
            raise ValueError(f"{self.key}: factor must be > 0 and round_to >= 1")


@dataclass(frozen=True)
class FormulaConstants:
    """Constants shared by the formulas; defaults are the community values.

    Basic income: flat hourly production every planet gets (metal 30, crystal 15), times the
    economy speed. `position_bonus` maps a resource to {planet position: multiplier added to
    that mine's output} (metal 8 -> 0.35, crystal 1 -> 0.40).

    Durations (seconds = hours * 3600 / speed):
        building/shipyard: (metal + crystal) / (divisor * (1 + robotics) * 2**nanite)
        research:          (metal + crystal) / (divisor * (1 + lab level))
    Early-level discount: when an item flags it, the divisor is multiplied by
    `max(early_discount_base - level * early_discount_per_level, 1.0)`.
    The `*_key` fields name the catalog items whose levels feed the duration and production
    formulas. Research speed is `economy_speed * serverData researchDurationDivisor` (16 here,
    not 8); `research_time_divisor` is the 1000 of the formula and is NOT that server value.
    Each mine output gets `plasma_bonus_per_level[resource] * level(plasma_key)` added to its
    multiplier, besides the position bonus. Floors: per output row (each resource), satellites
    per unit before multiplying by the amount; mines are taken at 100% production. Durations
    have a 1-second minimum, a named constant that lives in the durations module.
    """

    basic_income_metal: float = 30.0
    basic_income_crystal: float = 15.0
    basic_income_deuterium: float = 0.0
    position_bonus: Mapping[ResourceKind, Mapping[int, float]] = field(default_factory=dict)
    storage_base: int = 5000
    storage_scale: float = 2.5
    storage_exponent: float = 20 / 33
    building_duration_divisor: float = 2500.0
    research_time_divisor: float = 1000.0
    shipyard_duration_divisor: float = 2500.0
    early_discount_base: float = 4.0
    early_discount_per_level: float = 0.5
    robotics_key: ItemKey = "roboticsFactory"
    nanite_key: ItemKey = "naniteFactory"
    shipyard_key: ItemKey = "shipyard"
    lab_key: ItemKey = "researchLaboratory"
    plasma_key: ItemKey = "plasmaTechnology"
    solar_plant_key: ItemKey = "solarPlant"
    solar_satellite_key: ItemKey = "solarSatellite"
    plasma_bonus_per_level: Mapping[ResourceKind, float] = field(
        default_factory=lambda: {
            ResourceKind.METAL: 0.01,
            ResourceKind.CRYSTAL: 0.0066,
            ResourceKind.DEUTERIUM: 0.0033,
        }
    )


@dataclass(frozen=True)
class UniverseParams:
    """Speeds and class bonuses of the universe. Building and shipyard times use `economy_speed`.

    `research_speed` is the already multiplied research speed (see `FormulaConstants`).
    The explorer bonuses apply to the Discoverer class (research time and expedition finds).
    """

    economy_speed: float = 1.0
    research_speed: float = 1.0
    explorer_research_bonus: float = 0.25
    explorer_expedition_bonus: float = 0.5

    def __post_init__(self) -> None:
        if self.economy_speed <= 0 or self.research_speed <= 0:
            raise ValueError("universe speeds must be > 0")


@dataclass(frozen=True)
class PlanetParams:
    """Fixed traits of a planet: slot (1..15) and the maximum temperature in Celsius."""

    position: int
    max_temperature: int

    def __post_init__(self) -> None:
        if not MIN_POSITION <= self.position <= MAX_PLANET_POSITION:
            raise ValueError(
                f"position must be in {MIN_POSITION}..{MAX_PLANET_POSITION}, got {self.position}"
            )


@dataclass(frozen=True)
class GameRules:
    """Everything static the planner needs: constants, universe speeds and the item specs."""

    constants: FormulaConstants
    universe: UniverseParams
    items: Mapping[ItemKey, ItemSpec]

    def spec(self, key: ItemKey) -> ItemSpec:
        """The spec of `key`; UnknownItemError when the rules do not know it."""
        try:
            return self.items[key]
        except KeyError:
            raise UnknownItemError(f"unknown item: {key!r}") from None

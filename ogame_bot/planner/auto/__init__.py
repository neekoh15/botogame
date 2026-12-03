"""Auto rules: steps the bot adds to the defined paths (storage, energy), as contracts."""

from ogame_bot.planner.auto.contracts import (
    AutoConfig,
    AutoInputs,
    AutoPlan,
    AutoPlanner,
    AutoReason,
    AutoRule,
    AutoStep,
    CapReached,
    EconomyConfig,
    EnergyConfig,
    PlanetEconomy,
    RuleOutput,
    StorageConfig,
)
from ogame_bot.planner.auto.economy import EconomyRule
from ogame_bot.planner.auto.energy import EnergyRule
from ogame_bot.planner.auto.extend import AutoStepPlanner
from ogame_bot.planner.auto.storage_cost import StorageCostRule
from ogame_bot.planner.auto.storage_fill import StorageFillRule

__all__ = [
    "AutoConfig",
    "AutoInputs",
    "AutoPlan",
    "AutoPlanner",
    "AutoReason",
    "AutoRule",
    "AutoStep",
    "AutoStepPlanner",
    "CapReached",
    "EconomyConfig",
    "EconomyRule",
    "EnergyConfig",
    "EnergyRule",
    "PlanetEconomy",
    "RuleOutput",
    "StorageConfig",
    "StorageCostRule",
    "StorageFillRule",
]

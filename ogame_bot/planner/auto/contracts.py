"""Contracts of the auto rules: the inputs they read and the steps they ask to insert.

Pure data and Protocols; the rules (storage, energy) and the planner that merges their steps
into the paths implement them elsewhere.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Protocol

from ogame_bot.planner.dispatch_types import WorldView
from ogame_bot.planner.next_step import PlanWorld
from ogame_bot.planner.paths import PathSet, PathSetProgress, PathStep
from ogame_bot.planner.specs import ItemKey, ResourceKind
from ogame_bot.planner.states import Amounts, QueuedJob, QueueKind

DEFAULT_FILL_RATIO = 0.8


@dataclass(frozen=True)
class StorageConfig:
    """Storage rule settings: `caps` is the highest storage level allowed per resource;
    a store is upgraded once its stock reaches `fill_ratio` of its capacity."""

    caps: Mapping[ResourceKind, int]
    fill_ratio: float = DEFAULT_FILL_RATIO


@dataclass(frozen=True)
class EnergyConfig:
    """Energy rule settings."""

    enabled: bool = True


SECONDS_PER_MINUTE = 60


@dataclass(frozen=True)
class EconomyConfig:
    """Economy pull-forward rule settings: how many minutes a waiting head may be delayed and the
    solar plant level it never exceeds."""

    enabled: bool = True
    tolerance_minutes: float = 0.0
    max_solar_level: int = 25
    """Highest solar plant level the rule may propose."""

    @property
    def tolerance_seconds(self) -> float:
        """The tolerated delay of a waiting head, in seconds."""
        return self.tolerance_minutes * SECONDS_PER_MINUTE


@dataclass(frozen=True)
class AutoConfig:
    """Which auto rules are on; a rule with no config is off."""

    storage: StorageConfig | None = None
    energy: EnergyConfig | None = None
    economy: EconomyConfig | None = None


@dataclass(frozen=True)
class PlanetEconomy:
    """What a planet holds live: storage capacity and income per second per resource, the
    energy balance, the planet's maximum temperature and, when known, the energy per hour
    it produces from every source (None: only the solar plant is counted)."""

    capacity: Amounts
    rate: Amounts
    energy: int
    max_temperature: int
    energy_produced: int | None = None


class AutoReason(StrEnum):
    """Why an auto step exists."""

    STORAGE_FOR_COST = "storage_for_cost"
    STORAGE_FILLING = "storage_filling"
    ENERGY_DEFICIT = "energy_deficit"
    ECONOMY_PULL_FORWARD = "economy_pull_forward"


@dataclass(frozen=True)
class AutoInputs:
    """Everything a rule reads: its config, the paths and their progress, the world now, the
    jobs already queued and the live economy of each planet (by planet id)."""

    rules: AutoConfig
    paths: PathSet
    progress: PathSetProgress
    view: WorldView
    queued: tuple[QueuedJob, ...]
    economies: Mapping[int, PlanetEconomy]

    @property
    def world(self) -> PlanWorld:
        """The paths, progress, view and queued jobs, as `pending_steps` takes them."""
        return PlanWorld(self.paths, self.progress, self.view, self.queued)


@dataclass(frozen=True)
class AutoStep:
    """A step a rule asks to add on `planet_id`. `for_item` / `for_level` name the path step
    it serves, when there is one. `saved_seconds` is the time an economy step saves, when known."""

    planet_id: int
    step: PathStep
    reason: AutoReason
    for_item: ItemKey | None = None
    for_level: int | None = None
    saved_seconds: float | None = None


@dataclass(frozen=True)
class CapReached:
    """A storage need that the configured cap forbids: the store would have to reach
    `needed_level` but may only reach `cap`, so `for_item` level `for_level` cannot be paid.
    `queue` is the storage's queue (always BUILDING), not the served item's."""

    planet_id: int
    queue: QueueKind
    storage_item: ItemKey
    needed_level: int
    cap: int
    for_item: ItemKey | None
    for_level: int | None


@dataclass(frozen=True)
class RuleOutput:
    """What one rule returns."""

    steps: tuple[AutoStep, ...] = ()
    caps_reached: tuple[CapReached, ...] = ()


class AutoRule(Protocol):
    """A rule: reads the inputs, returns steps and caps hit."""

    def __call__(self, inputs: AutoInputs) -> RuleOutput: ...


@dataclass(frozen=True)
class AutoPlan:
    """The paths with auto steps inserted (`paths`), the steps added and the caps hit."""

    paths: PathSet
    steps: tuple[AutoStep, ...] = field(default_factory=tuple)
    caps_reached: tuple[CapReached, ...] = field(default_factory=tuple)


class AutoPlanner(Protocol):
    """Runs the rules and merges their steps into the paths."""

    def plan(self, inputs: AutoInputs) -> AutoPlan: ...

"""Storage fill rule: upgrade a store that is about to overflow before the path would spend."""

import math
from dataclasses import dataclass

from ogame_bot.planner.auto.contracts import (
    AutoInputs,
    AutoReason,
    AutoStep,
    PlanetEconomy,
    RuleOutput,
    StorageConfig,
)
from ogame_bot.planner.dispatch_types import PlanetView
from ogame_bot.planner.formulas.capacity import storage_key
from ogame_bot.planner.next_step import PendingStep, pending_steps
from ogame_bot.planner.paths import PathStep, auto_step_id
from ogame_bot.planner.specs import GameRules, ResourceKind
from ogame_bot.planner.states import Amounts, QueueKind

_STORED = (ResourceKind.METAL, ResourceKind.CRYSTAL, ResourceKind.DEUTERIUM)


def _amount(amounts: Amounts, resource: ResourceKind) -> float:
    return getattr(amounts, resource.value)


def _seconds_to_afford(cost: Amounts, stock: Amounts, rate: Amounts) -> float:
    """Seconds until `stock` grows by `rate` per second to cover `cost` (inf if never)."""
    wait = 0.0
    for resource in _STORED:
        shortfall = _amount(cost, resource) - _amount(stock, resource)
        if shortfall <= 0:
            continue
        income = _amount(rate, resource)
        if income <= 0:
            return math.inf
        wait = max(wait, shortfall / income)
    return wait


@dataclass(frozen=True)
class StorageFillRule:
    """Adds a storage step for a resource whose store is nearly full and would overflow before
    the planet's next path step can start. Nothing is added at the configured cap, and a
    store below capacity with no income is left alone. Hitting the cap is not reported: no
    path step is waiting on the storage."""

    config: StorageConfig
    rules: GameRules

    def __call__(self, inputs: AutoInputs) -> RuleOutput:
        pending = pending_steps(
            self.rules, inputs.paths, inputs.progress, inputs.view, inputs.queued
        )
        steps: list[AutoStep] = []
        for planet_id, economy in inputs.economies.items():
            planet = inputs.view.planets.get(planet_id)
            if planet is None:
                continue
            start = _soonest_start(planet_id, planet, economy, pending)
            steps.extend(self._fill_steps(planet_id, planet, economy, start))
        return RuleOutput(steps=tuple(steps))

    def _fill_steps(
        self, planet_id: int, planet: PlanetView, economy: PlanetEconomy, start: float
    ) -> list[AutoStep]:
        steps = []
        for resource in _STORED:
            if not self._fills_before(planet, economy, resource, start):
                continue
            item = storage_key(self.rules, resource)
            level = planet.levels.get(item, 0)
            if level + 1 > self.config.caps.get(resource, 0):
                continue
            path_step = PathStep(auto_step_id(item, level + 1), item, QueueKind.BUILDING, level + 1)
            steps.append(AutoStep(planet_id, path_step, AutoReason.STORAGE_FILLING))
        return steps

    def _fills_before(
        self, planet: PlanetView, economy: PlanetEconomy, resource: ResourceKind, start: float
    ) -> bool:
        capacity = _amount(economy.capacity, resource)
        stock = _amount(planet.stock, resource)
        if capacity <= 0 or stock < self.config.fill_ratio * capacity:
            return False
        if stock >= capacity:
            return start > 0
        rate = _amount(economy.rate, resource)
        return rate > 0 and start > (capacity - stock) / rate


def _soonest_start(
    planet_id: int, planet: PlanetView, economy: PlanetEconomy, pending: tuple[PendingStep, ...]
) -> float:
    """Seconds until the planet's earliest pending step could start (inf if it has none)."""
    starts = [
        max(step.queue_free_in, _seconds_to_afford(step.cost, planet.stock, economy.rate))
        for step in pending
        if step.planet_id == planet_id
    ]
    return min(starts, default=math.inf)

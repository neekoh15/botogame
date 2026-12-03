"""Storage rule for costs: a step that costs more of a resource than the paying planet can
hold gets a storage upgrade ahead of it, to the lowest level that fits."""

import logging
from collections.abc import Iterator
from dataclasses import dataclass

from ogame_bot.planner.auto.contracts import (
    AutoInputs,
    AutoReason,
    AutoStep,
    CapReached,
    RuleOutput,
    StorageConfig,
)
from ogame_bot.planner.dispatch_heads import find_heads
from ogame_bot.planner.formulas.capacity import storage_key, storage_level_for
from ogame_bot.planner.formulas.costs import cost_at
from ogame_bot.planner.next_step import pending_steps
from ogame_bot.planner.paths import PathStep, auto_step_id, is_auto
from ogame_bot.planner.specs import GameRules, ItemKey, ResourceKind
from ogame_bot.planner.states import Amounts, QueueKind

_log = logging.getLogger(__name__)

_STORED = (ResourceKind.METAL, ResourceKind.CRYSTAL, ResourceKind.DEUTERIUM)
_NO_CAP = 0
"""Cap of a resource the config does not list: its store may not be upgraded."""


@dataclass(frozen=True)
class _Purchase:
    """A priced step to afford: who pays, what it costs and the item/level it serves."""

    planet_id: int
    cost: Amounts
    item: ItemKey
    level: int | None


@dataclass(frozen=True)
class StorageCostRule:
    """Upgrades the store of every resource whose cost exceeds what the paying planet can hold.

    Looks at the next research and building step of each queue and at one unit of each
    shipyard head. `game_rules` prices the steps and gives the storage buildings.
    """

    config: StorageConfig
    game_rules: GameRules

    def __call__(self, inputs: AutoInputs) -> RuleOutput:
        steps: list[AutoStep] = []
        caps: list[CapReached] = []
        for purchase in self._purchases(inputs):
            for resource in _STORED:
                outcome = self._need(inputs, purchase, resource)
                if isinstance(outcome, AutoStep):
                    steps.append(outcome)
                elif outcome is not None:
                    caps.append(outcome)
        return RuleOutput(tuple(steps), tuple(caps))

    def _purchases(self, inputs: AutoInputs) -> Iterator[_Purchase]:
        rules = self.game_rules
        pending = pending_steps(rules, inputs.paths, inputs.progress, inputs.view, inputs.queued)
        for step in pending:
            if not is_auto(step.ref):
                yield _Purchase(step.planet_id, step.cost, step.step.item, step.level)
        for head in find_heads(inputs.paths, inputs.progress, inputs.view):
            if head.step.queue is QueueKind.SHIPYARD and not is_auto(head.ref):
                unit = cost_at(rules.spec(head.step.item), 1)
                yield _Purchase(head.planet_id, unit, head.step.item, None)

    def _need(
        self, inputs: AutoInputs, purchase: _Purchase, resource: ResourceKind
    ) -> AutoStep | CapReached | None:
        economy = inputs.economies.get(purchase.planet_id)
        if economy is None:
            return None
        planet = inputs.view.planets[purchase.planet_id]
        cost = getattr(purchase.cost, resource.value)
        capacity = getattr(economy.capacity, resource.value)
        if cost <= capacity or getattr(planet.stock, resource.value) >= cost:
            return None
        item = storage_key(self.game_rules, resource)
        try:
            needed = storage_level_for(
                self.game_rules.constants, int(cost), planet.levels.get(item, 0), int(capacity)
            )
        except ValueError:
            _log.debug(
                "no storage level fits %s %s on planet %s", resource, cost, purchase.planet_id
            )
            return None
        return self._upgrade(purchase, item, needed, resource)

    def _upgrade(
        self, purchase: _Purchase, item: ItemKey, needed: int, resource: ResourceKind
    ) -> AutoStep | CapReached:
        cap = self.config.caps.get(resource, _NO_CAP)
        if needed > cap:
            return CapReached(
                purchase.planet_id,
                QueueKind.BUILDING,
                item,
                needed,
                cap,
                purchase.item,
                purchase.level,
            )
        step = PathStep(auto_step_id(item, needed), item, QueueKind.BUILDING, needed)
        return AutoStep(
            purchase.planet_id, step, AutoReason.STORAGE_FOR_COST, purchase.item, purchase.level
        )

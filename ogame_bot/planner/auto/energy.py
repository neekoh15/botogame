"""Energy rule: solar satellites when the solar plant is capped and energy is short."""

import math
from collections.abc import Mapping

from ogame_bot.planner.auto.contracts import (
    AutoInputs,
    AutoReason,
    AutoStep,
    EnergyConfig,
    RuleOutput,
)
from ogame_bot.planner.formulas.energy import energy_use_increase, satellite_energy
from ogame_bot.planner.next_step import PendingStep, pending_steps
from ogame_bot.planner.paths import Path, PathStep, auto_step_id
from ogame_bot.planner.specs import GameRules, ItemKey
from ogame_bot.planner.states import QueuedJob, QueueKind


class EnergyRule:
    """Asks for one batch of solar satellites per planet whose energy is, or is about to be,
    negative once the solar plant can grow no more.

    The solar cap is the highest solar plant target in the planet's path (no solar steps means
    capped); below it the path's own solar steps handle energy and the rule stays quiet. The
    satellites already queued on the planet count as energy on the way. The batch size is the
    step's `target` (units still to build) and the id is `auto_step_id(satellite, target)`, so
    the same need gives the same id on every tick.
    """

    def __init__(self, config: EnergyConfig, rules: GameRules) -> None:
        self._config = config
        self._rules = rules

    def __call__(self, inputs: AutoInputs) -> RuleOutput:
        if not self._config.enabled:
            return RuleOutput()
        pending = {
            step.planet_id: step
            for step in pending_steps(
                self._rules, inputs.paths, inputs.progress, inputs.view, inputs.queued
            )
            if step.step.queue is QueueKind.BUILDING
        }
        steps = []
        for planet_id, path in sorted(inputs.paths.planets.items()):
            step = self._planet_step(inputs, planet_id, path, pending.get(planet_id))
            if step is not None:
                steps.append(step)
        return RuleOutput(steps=tuple(steps))

    def _planet_step(
        self, inputs: AutoInputs, planet_id: int, path: Path, upcoming: PendingStep | None
    ) -> AutoStep | None:
        economy = inputs.economies.get(planet_id)
        planet = inputs.view.planets.get(planet_id)
        if economy is None or planet is None or not self._solar_capped(planet.levels, path):
            return None
        satellite = self._rules.constants.solar_satellite_key
        per_unit = satellite_energy(self._rules.spec(satellite), economy.max_temperature)
        if per_unit <= 0:
            return None
        balance = economy.energy + per_unit * _queued_units(inputs.queued, planet_id, satellite)
        deficit, served = self._deficit(balance, upcoming)
        if deficit <= 0:
            return None
        batch = math.ceil(deficit / per_unit)
        step = PathStep(auto_step_id(satellite, batch), satellite, QueueKind.SHIPYARD, batch)
        item = served.step.item if served else None
        level = served.level if served else None
        return AutoStep(planet_id, step, AutoReason.ENERGY_DEFICIT, item, level)

    def _solar_capped(self, levels: Mapping[ItemKey, int], path: Path) -> bool:
        solar = self._rules.constants.solar_plant_key
        cap = max((s.target for s in path.steps if s.item == solar), default=0)
        return levels.get(solar, 0) >= cap

    def _deficit(
        self, balance: int, upcoming: PendingStep | None
    ) -> tuple[int, PendingStep | None]:
        if balance < 0:
            return -balance, None
        if upcoming is None:
            return 0, None
        spec = self._rules.spec(upcoming.step.item)
        return energy_use_increase(spec, upcoming.level) - balance, upcoming


def _queued_units(queued: tuple[QueuedJob, ...], planet_id: int, item: ItemKey) -> int:
    return sum(
        job.level_or_amount
        for job in queued
        if job.queue is QueueKind.SHIPYARD and job.planet_id == planet_id and job.item == item
    )

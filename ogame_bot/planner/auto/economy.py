"""Economy rule: pull the next mine step forward while the building head waits for resources."""

import math
from dataclasses import dataclass, replace

from ogame_bot.planner.auto.contracts import (
    AutoInputs,
    AutoReason,
    AutoStep,
    EconomyConfig,
    PlanetEconomy,
    RuleOutput,
)
from ogame_bot.planner.auto.economy_candidates import (
    MineCandidate,
    affordable_mines,
    mine_energy_increase,
    solar_candidate,
)
from ogame_bot.planner.auto.economy_heads import EconomyWorld, economy_world
from ogame_bot.planner.auto.economy_sim import Boost, ready_times
from ogame_bot.planner.dispatch_heads import levels_for
from ogame_bot.planner.formulas.durations import DurationContext, duration_seconds
from ogame_bot.planner.formulas.energy import energy_output
from ogame_bot.planner.formulas.mine_gain import mine_rate_increase
from ogame_bot.planner.formulas.solar_gain import EnergySupply, solar_rate_increase
from ogame_bot.planner.paths import PathStep, StepRef, auto_step_id
from ogame_bot.planner.specs import GameRules, ItemSpec
from ogame_bot.planner.states import Amounts, QueueKind

_WAIT_DECIMALS = 3
"""Waits closer than a millisecond tie, so float noise does not pick the winner."""


_DELAY_EPSILON = 1e-6
"""Seconds of float noise between two equal ready times: never a real delay."""


@dataclass(frozen=True)
class _Outcome:
    """A candidate that delays no head beyond the tolerance, and the waits it leaves."""

    candidate: MineCandidate
    longest_wait: float


@dataclass(frozen=True)
class EconomyRule:
    """Builds the next mine step of a planet's path early while its building queue is idle and
    its head cannot be paid yet, when no head waiting on the planet's resources is delayed by
    more than `config.tolerance_minutes`. When the planet's energy is short (negative, or too
    low for a mine) its next solar plant step competes too, up to `config.max_solar_level`.

    Among the mines that pass, the one leaving the shortest longest wait wins (ties go to the
    earlier path step); it is built even when that wait does not change, as free production.
    Register it after the other rules: they act on the same queue and take precedence.
    """

    config: EconomyConfig
    rules: GameRules

    def __call__(self, inputs: AutoInputs) -> RuleOutput:
        if not self.config.enabled:
            return RuleOutput()
        steps = []
        for planet_id in sorted(inputs.paths.planets):
            world = economy_world(self.rules, inputs, planet_id)
            step = self._planet_step(inputs, world) if world else None
            if step is not None:
                steps.append(step)
        return RuleOutput(steps=tuple(steps))

    def _planet_step(self, inputs: AutoInputs, world: EconomyWorld) -> AutoStep | None:
        without = ready_times(world.stock, inputs.economies[world.planet_id].rate, world.heads)
        accepted = [
            outcome
            for candidate in self._candidates(inputs, world)
            if candidate.ref != world.building_head.ref
            and (outcome := self._outcome(inputs, world, candidate, without)) is not None
        ]
        if not accepted:
            return None
        best = min(
            accepted, key=lambda o: (round(o.longest_wait, _WAIT_DECIMALS), o.candidate.index)
        )
        return self._auto_step(inputs, world, best, max(without.values()) - best.longest_wait)

    def _candidates(self, inputs: AutoInputs, world: EconomyWorld) -> list[MineCandidate]:
        """The mines the planet's energy covers, plus its next solar plant step when energy is
        short: the balance is negative or a mine was left out for want of energy."""
        balance = inputs.economies[world.planet_id].energy
        mines = list(affordable_mines(self.rules, inputs, world.planet_id, world.stock))
        fits = [m for m in mines if mine_energy_increase(self.rules, m) <= balance]
        short = balance < 0 or len(fits) < len(mines)
        solar = (
            solar_candidate(
                self.rules, inputs, world.planet_id, world.stock, self.config.max_solar_level
            )
            if short
            else None
        )
        return [*fits, *([solar] if solar else [])]

    def _boost_rate(self, inputs: AutoInputs, planet_id: int, candidate: MineCandidate) -> Amounts:
        economy = inputs.economies[planet_id]
        item = candidate.step.item
        spec = self.rules.spec(item)
        if item == self.rules.constants.solar_plant_key:
            other = _other_energy(spec, candidate.level - 1, economy)
            supply = EnergySupply(economy.energy, other)
            return solar_rate_increase(self.rules, spec, candidate.level, supply, economy.rate)
        return mine_rate_increase(self.rules, spec, candidate.level, economy.rate)

    def _outcome(
        self,
        inputs: AutoInputs,
        world: EconomyWorld,
        candidate: MineCandidate,
        without: dict[StepRef, float],
    ) -> _Outcome | None:
        rate = inputs.economies[world.planet_id].rate
        build_s = self._build_seconds(inputs, world.planet_id, candidate)
        boost = Boost(build_s, self._boost_rate(inputs, world.planet_id, candidate))
        heads = [
            replace(h, not_before=max(h.not_before, build_s))
            if h.ref == world.building_head.ref
            else h
            for h in world.heads
        ]
        with_mine = ready_times(world.stock - candidate.cost, rate, heads, boost)
        if any(self._too_late(without[ref], t) for ref, t in with_mine.items()):
            return None
        return _Outcome(candidate, max(with_mine.values()))

    def _too_late(self, before: float, after: float) -> bool:
        if math.isinf(after):
            return not math.isinf(before)
        return after - before > self.config.tolerance_seconds + _DELAY_EPSILON

    def _build_seconds(self, inputs: AutoInputs, planet_id: int, candidate: MineCandidate) -> float:
        context = DurationContext(levels_for(inputs.view, planet_id), inputs.view.player_class)
        return duration_seconds(self.rules, candidate.step.item, candidate.level, context)

    def _auto_step(
        self, inputs: AutoInputs, world: EconomyWorld, best: _Outcome, saved: float
    ) -> AutoStep:
        candidate = best.candidate
        item = candidate.step.item
        step = PathStep(
            auto_step_id(item, candidate.level), item, QueueKind.BUILDING, candidate.level
        )
        served = _step_of(inputs, world.planet_id, world.building_head.ref)
        level = levels_for(inputs.view, world.planet_id).get(served.item, 0) + 1
        saved = saved if math.isfinite(saved) else 0.0
        return AutoStep(
            world.planet_id, step, AutoReason.ECONOMY_PULL_FORWARD, served.item, level, saved
        )


def _step_of(inputs: AutoInputs, planet_id: int, ref: StepRef) -> PathStep:
    return next(s for s in inputs.paths.planets[planet_id].steps if s.id == ref.step_id)


def _other_energy(plant: ItemSpec, level: int, economy: PlanetEconomy) -> int:
    """Energy per hour the planet makes besides its solar plant at `level`; 0 when the total
    is unknown."""
    if economy.energy_produced is None:
        return 0
    return max(0, economy.energy_produced - energy_output(plant, level))

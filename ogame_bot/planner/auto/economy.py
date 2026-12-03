"""Economy rule: pull the next mine step forward while the building head waits for resources."""

import math
from dataclasses import dataclass, replace

from ogame_bot.planner.auto.contracts import (
    AutoInputs,
    AutoReason,
    AutoStep,
    EconomyConfig,
    RuleOutput,
)
from ogame_bot.planner.auto.economy_candidates import MineCandidate, mine_candidates
from ogame_bot.planner.auto.economy_heads import EconomyWorld, economy_world
from ogame_bot.planner.auto.economy_sim import Boost, ready_times
from ogame_bot.planner.dispatch_heads import levels_for
from ogame_bot.planner.formulas.durations import DurationContext, duration_seconds
from ogame_bot.planner.formulas.mine_gain import mine_rate_increase
from ogame_bot.planner.paths import PathStep, StepRef, auto_step_id
from ogame_bot.planner.specs import GameRules
from ogame_bot.planner.states import QueueKind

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
    more than `config.tolerance_minutes`.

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
            for candidate in mine_candidates(self.rules, inputs, world.planet_id, world.stock)
            if candidate.ref != world.building_head.ref
            and (outcome := self._outcome(inputs, world, candidate, without)) is not None
        ]
        if not accepted:
            return None
        best = min(
            accepted, key=lambda o: (round(o.longest_wait, _WAIT_DECIMALS), o.candidate.index)
        )
        return self._auto_step(inputs, world, best, max(without.values()) - best.longest_wait)

    def _outcome(
        self,
        inputs: AutoInputs,
        world: EconomyWorld,
        candidate: MineCandidate,
        without: dict[StepRef, float],
    ) -> _Outcome | None:
        rate = inputs.economies[world.planet_id].rate
        build_s = self._build_seconds(inputs, world.planet_id, candidate)
        spec = self.rules.spec(candidate.step.item)
        boost = Boost(build_s, mine_rate_increase(self.rules, spec, candidate.level, rate))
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

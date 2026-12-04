"""Builds the plan line of a tick from the account and the tick result.

The adapter between the domain (`Account`, `TickResult`) and the pure pieces: it reads the account,
feeds the production estimator and returns the line to log, or None when it was already said.
"""

from collections.abc import Callable
from dataclasses import dataclass

from ogame_bot.domain.account import Account
from ogame_bot.domain.path_runner import TickResult
from ogame_bot.domain.standing import ASTROPHYSICS, CargoPriority
from ogame_bot.planner.auto.contracts import AutoStep, CapReached
from ogame_bot.planner.contracts import Amounts, ItemKey, QueueKind, StepRef, WaitReason
from ogame_bot.status.auto_reason import auto_reason, cap_text
from ogame_bot.status.fleet_probe import ExpeditionSlots
from ogame_bot.status.head_wait import HeadWait
from ogame_bot.status.names import NameOf
from ogame_bot.status.plan import PlanLogGate, QueueEntry, format_plan
from ogame_bot.status.production import ProductionEstimator

PATH_DONE = "camino completo"
CARGO_WAITS_ASTRO = "sin orden (cargueros desde Astrofisica 1)"
CARGO_WAITS_SURPLUS = "sin orden (cargueros con el excedente sobre la reserva)"
EXPEDITIONS_WAIT_ASTRO = "esperando Astrofisica 1"
_QUEUE_LABELS = {
    QueueKind.RESEARCH: "Investigacion",
    QueueKind.BUILDING: "Edificios",
    QueueKind.SHIPYARD: "Astillero",
}
_WAIT_TEXT = {
    WaitReason.CONFLICT: "esperando que termine otra cola",
    WaitReason.DEPENDENCY: "esperando un paso previo",
    WaitReason.QUEUE: "esperando su cola",
}


@dataclass(frozen=True)
class _Running:
    item: ItemKey
    amount: int
    finishes_at: float


class PlanReporter:
    """Turns each good tick into the plan line, but only when it is worth logging."""

    def __init__(
        self,
        account: Account,
        names: NameOf,
        slots: Callable[[], ExpeditionSlots | None],
        *,
        estimator: ProductionEstimator | None = None,
        cargo_priority: Callable[[], CargoPriority | None] = lambda: None,
        gate: PlanLogGate | None = None,
    ) -> None:
        self._account = account
        self._name = names
        self._slots = slots
        self._estimator = estimator or ProductionEstimator()
        self._gate = gate or PlanLogGate()
        self._cargo_priority = cargo_priority
        self._spent_last_tick: set[int] = set()
        self._expeditions_last_tick = 0

    def line(self, now: float, result: TickResult) -> str | None:
        """The plan line to log for this tick, or None when it repeats the last one."""
        self._observe_production(now, result)
        entries = self._entries(now, result)
        return format_plan(entries) if self._gate.should_log(entries, now) else None

    def _observe_production(self, now: float, result: TickResult) -> None:
        in_flight = self._slots()
        returned = in_flight is not None and in_flight.used < self._expeditions_last_tick
        standing_planets = {order.planet_id for order in result.standing}
        for planet in self._account.planets.values():
            tainted = (
                returned or planet.id in self._spent_last_tick or planet.id in standing_planets
            )
            self._estimator.observe(planet.id, now, planet.stock, tainted=tainted)
        self._spent_last_tick = standing_planets | {job.planet_id for job in result.jobs}
        self._expeditions_last_tick = in_flight.used if in_flight is not None else 0

    def _entries(self, now: float, result: TickResult) -> list[QueueEntry]:
        paths = self._account.path_set()
        accepted = {job.ref: paths.step(job.ref).queue for job in result.jobs}
        queues: list[tuple[int, QueueKind]] = []
        if self._account.research_path is not None:
            queues.append((self._account.research_planet_id, QueueKind.RESEARCH))
        planets = [p for p in self._account.planets.values() if p.path is not None]
        for planet in planets:
            queues.extend([(planet.id, QueueKind.BUILDING), (planet.id, QueueKind.SHIPYARD)])
        entries = [
            self._queue_entry(now, result, accepted, planet_id, queue, len(planets) > 1)
            for planet_id, queue in queues
        ]
        entries.append(self._expeditions_entry())
        return entries

    def _queue_entry(
        self,
        now: float,
        result: TickResult,
        accepted: dict[StepRef, QueueKind],
        planet_id: int,
        queue: QueueKind,
        several_planets: bool,
    ) -> QueueEntry:
        label = _QUEUE_LABELS[queue]
        if several_planets and queue is not QueueKind.RESEARCH:
            label += f" {self._account.planet(planet_id).coords}"
        running = self._running(now, result, accepted, planet_id, queue)
        if running is not None:
            what = self._what(running.item, running.amount, queue)
            # a running shipyard batch may be smaller than the step's target, so it has no level
            level = None if queue is QueueKind.SHIPYARD else running.amount
            reason = self._reason(planet_id, queue, running.item, level)
            return QueueEntry(label, what, finishes_at=running.finishes_at, reason=reason)
        wait = next((w for w in result.waits if (w.planet_id, w.queue) == (planet_id, queue)), None)
        if wait is None:
            return QueueEntry(label, text=self._idle_text(queue))
        return self._waiting_entry(label, wait)

    def _auto_step(
        self, planet_id: int, queue: QueueKind, item: ItemKey, level: int | None
    ) -> AutoStep | None:
        plan = self._account.auto_plan()
        steps = plan.steps if plan is not None else ()
        return next(
            (
                s
                for s in steps
                if (s.planet_id, s.step.queue, s.step.item) == (planet_id, queue, item)
                and level in (None, s.step.target)
            ),
            None,
        )

    def _reason(self, planet_id: int, queue: QueueKind, item: ItemKey, level: int | None) -> str:
        step = self._auto_step(planet_id, queue, item, level)
        return auto_reason(step, self._name) if step is not None else ""

    def _cap_of(self, wait: HeadWait) -> CapReached | None:
        """The cap that blocks this head: a head is blocked when it is the item the cap serves
        (caps are always on the planet's building queue, the storage's)."""
        plan = self._account.auto_plan()
        caps = plan.caps_reached if plan is not None else ()
        return next(
            (
                c
                for c in caps
                if (c.planet_id, c.for_item, c.for_level) == (wait.planet_id, wait.item, wait.level)
            ),
            None,
        )

    def _running(
        self,
        now: float,
        result: TickResult,
        accepted: dict[StepRef, QueueKind],
        planet_id: int,
        queue: QueueKind,
    ) -> _Running | None:
        for job in result.jobs:
            if job.planet_id == planet_id and accepted[job.ref] is queue:
                return _Running(job.item, job.level_or_amount, now + job.duration)
        for queued in self._account.planet(planet_id).queued_jobs():
            if queued.queue is queue:
                return _Running(queued.item, queued.level_or_amount, now + queued.finishes_in)
        return None

    def _waiting_entry(self, label: str, wait: HeadWait) -> QueueEntry:
        what = self._what(wait.item, wait.level, wait.queue)
        cap = self._cap_of(wait)
        if cap is not None:
            return QueueEntry(label, text=f"{what} ({cap_text(cap, self._name)})")
        if wait.wait is WaitReason.RESOURCES and wait.cost is not None:
            return QueueEntry(
                label,
                what,
                missing=wait.cost - wait.stock,
                rate=self._income(wait),
                reason=self._reason(wait.planet_id, wait.queue, wait.item, wait.level),
            )
        if wait.wait is WaitReason.REQUIREMENTS:
            return QueueEntry(label, text=f"{what} (requiere {self._requirements(wait)})")
        return QueueEntry(label, text=f"{what} ({_WAIT_TEXT.get(wait.wait, 'en espera')})")

    def _income(self, wait: HeadWait) -> Amounts | None:
        """Income per second of the planet that pays: the live rate the game reports, else the
        estimate from observed stock. The research queue is paid by the research planet."""
        paying = (
            self._account.research_planet_id if wait.queue is QueueKind.RESEARCH else wait.planet_id
        )
        live = self._account.planet(paying).rate
        return live if live is not None else self._estimator.rate(paying)

    def _requirements(self, wait: HeadWait) -> str:
        needs = ", ".join(f"{self._name(key)} {level}" for key, level in wait.requirements.items())
        return needs or "requisitos sin cumplir"

    def _what(self, item: ItemKey, amount: int, queue: QueueKind) -> str:
        """`Espionaje 4` for a level, `Carguero grande x5` for a batch of ships."""
        if queue is QueueKind.SHIPYARD:
            return f"{self._name(item)} x{amount}"
        return f"{self._name(item)} {amount}"

    def _idle_text(self, queue: QueueKind) -> str:
        if queue is not QueueKind.SHIPYARD:
            return PATH_DONE
        astro = self._account.research.get(ASTROPHYSICS)
        if astro is None or astro.level < 1:
            return CARGO_WAITS_ASTRO
        priority = self._cargo_priority()
        if priority is not None:
            done, goal = f"{priority.owned:,.0f}", f"{priority.target:,.0f}"
            share = f" ({priority.share:.0%} de la produccion)" if priority.share < 1 else ""
            return f"cargueros con prioridad{share}: {done} de {goal} capacidad"
        return CARGO_WAITS_SURPLUS

    def _expeditions_entry(self) -> QueueEntry:
        astro = self._account.research.get(ASTROPHYSICS)
        if astro is None or astro.level < 1:
            return QueueEntry("Expediciones", text=EXPEDITIONS_WAIT_ASTRO)
        slots = self._slots()
        if slots is None:
            return QueueEntry("Expediciones", text="sin datos de las ranuras")
        return QueueEntry("Expediciones", text=f"{slots.used}/{slots.max} en vuelo")

"""Turns the account and a tick report into an immutable `Snapshot`, copying every value.

It runs synchronously inside the tick (no awaits), so it sees the account between mutations.
"""

import copy
from collections.abc import Callable, Mapping, Sequence
from datetime import datetime

from ogame_bot.bot_loop import TickReport
from ogame_bot.debug_api.snapshot import (
    CensusEntry,
    FleetSlots,
    HeadWaitView,
    PlanetState,
    PlanView,
    QueueItem,
    Resources,
    Snapshot,
    StartedView,
    StateView,
    ThreatView,
    TickData,
)
from ogame_bot.defense.format import coords_text
from ogame_bot.defense.model import Threat
from ogame_bot.domain.account import Account
from ogame_bot.domain.fleet_census import FleetCensus
from ogame_bot.domain.path_runner import TickResult
from ogame_bot.domain.planet import Planet
from ogame_bot.game.models import FleetStatus
from ogame_bot.planner.contracts import Amounts
from ogame_bot.status.head_wait import HeadWait

OUTCOME_OK = "ok"
OUTCOME_ERROR = "error"

FleetStatusSource = Callable[[], FleetStatus | None]
MetricsSource = Callable[[], Mapping[str, object] | None]
ThreatSource = Callable[[], Sequence[Threat]]
CensusSource = Callable[[], FleetCensus | None]


def _resources(amounts: Amounts) -> Resources:
    return Resources(metal=amounts.metal, crystal=amounts.crystal, deuterium=amounts.deuterium)


def local_iso(epoch: float) -> str:
    """Local ISO-8601 time, to the second."""
    return datetime.fromtimestamp(epoch).astimezone().isoformat(timespec="seconds")


class SnapshotBuilder:
    """Reads the account (public attributes only) and the injected sources of the last reads."""

    def __init__(
        self,
        account: Account,
        fleet_status: FleetStatusSource,
        metrics_today: MetricsSource,
        threats: ThreatSource = lambda: (),
        census: CensusSource = lambda: None,
    ) -> None:
        self._account = account
        self._fleet_status = fleet_status
        self._metrics_today = metrics_today
        self._threats = threats
        self._census = census

    def build(self, report: TickReport, previous: Snapshot | None) -> Snapshot:
        """The snapshot after `report`; a failed tick keeps the previous data."""
        data = previous.data if previous is not None else None
        if report.error is None and report.result is not None:
            data = self._data(report, report.result)
        return Snapshot(
            taken_at=report.at,
            tick_duration_s=report.duration,
            outcome=OUTCOME_OK if report.error is None else OUTCOME_ERROR,
            error=report.error,
            failed_recoveries=report.failed_recoveries,
            data=data,
        )

    def _data(self, report: TickReport, result: TickResult) -> TickData:
        status = self._fleet_status()
        today = self._metrics_today()
        return TickData(
            state=self._state(report.at, status),
            plan=self._plan(report, result, status),
            metrics_today=copy.deepcopy(dict(today)) if today is not None else None,
        )

    def _state(self, now: float, status: FleetStatus | None) -> StateView:
        account = self._account
        planets = tuple(_planet(p) for p in account.planets.values())
        jobs = [
            QueueItem(
                queue=job.queue.value,
                planet_id=job.planet_id,
                item=job.item,
                level_or_amount=job.level_or_amount,
                finishes_at=local_iso(now + job.finishes_in),
                finishes_in_s=job.finishes_in,
            )
            for planet in account.planets.values()
            for job in planet.queued_jobs()
            if job.planet_id == planet.id
        ]
        return StateView(
            planets=planets,
            research={key: r.level for key, r in account.research.items()},
            queues=tuple(jobs),
            fleet=_fleet(status),
            threats=tuple(_threat(t) for t in self._threats()),
            fleet_census=_census(self._census()),
        )

    def _plan(self, report: TickReport, result: TickResult, status: FleetStatus | None) -> PlanView:
        started = [
            StartedView(
                planet_id=o.planet_id, item=o.item, level_or_amount=o.amount, kind="standing"
            )
            for o in result.standing
        ] + [
            StartedView(
                planet_id=j.planet_id, item=j.item, level_or_amount=j.level_or_amount, kind="path"
            )
            for j in result.jobs
        ]
        return PlanView(
            plan_line=report.plan_line,
            waits=tuple(_wait(w) for w in result.waits),
            started_last_tick=tuple(started),
            expeditions_used=status.expeditions_used if status else None,
            expeditions_max=status.expeditions_max if status else None,
        )


def _planet(planet: Planet) -> PlanetState:
    return PlanetState(
        id=planet.id,
        coords=_coords(planet),
        resources=_resources(planet.stock),
        storage_capacity=_resources(planet.capacity) if planet.capacity is not None else None,
        buildings={k: b.level for k, b in planet.buildings.items()},
        ships={k: s.amount for k, s in planet.ships.items() if s.amount > 0},
        defenses={k: d.amount for k, d in planet.defenses.items() if d.amount > 0},
    )


def _census(census: FleetCensus | None) -> dict[str, CensusEntry] | None:
    if census is None:
        return None
    planet = census.planet
    flying = census.in_flight
    return {
        key: CensusEntry(
            planet=planet.get(key, 0),
            in_flight=flying.get(key, 0) if flying is not None else None,
            total=census.total(key),
        )
        for key in census.keys()
    }


def _threat(threat: Threat) -> ThreatView:
    return ThreatView(
        fleet_id=threat.fleet_id,
        kind=threat.kind.value,
        origin=coords_text(threat.origin) if threat.origin is not None else None,
        target=coords_text(threat.target) if threat.target is not None else None,
        arrival_at=local_iso(threat.arrival),
        seconds_to_impact=threat.seconds_to_impact,
        ship_count=threat.ship_count,
    )


def _fleet(status: FleetStatus | None) -> FleetSlots | None:
    if status is None:
        return None
    return FleetSlots(
        fleets_used=status.fleets_used,
        fleets_max=status.fleets_max,
        expeditions_used=status.expeditions_used,
        expeditions_max=status.expeditions_max,
    )


def _wait(wait: HeadWait) -> HeadWaitView:
    cost = wait.cost
    return HeadWaitView(
        planet_id=wait.planet_id,
        queue=wait.queue.value,
        item=wait.item,
        level=wait.level,
        reason=wait.wait.value,
        cost=_resources(cost) if cost is not None else None,
        stock=_resources(wait.stock),
        missing=_resources(cost - wait.stock) if cost is not None else None,
        requirements=dict(wait.requirements),
    )


def _coords(planet: Planet) -> str:
    c = planet.coords
    return f"{c.galaxy}:{c.system}:{c.position}"

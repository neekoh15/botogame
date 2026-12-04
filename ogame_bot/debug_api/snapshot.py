"""The immutable snapshot of the last tick: also the response models of the debug API.

Built once per tick from copies of the live objects (see `builder.py`), so the API never reads
anything the tick mutates. Nothing here can hold a cookie, a token or raw HTML.
"""

from pydantic import BaseModel, ConfigDict


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True)


class Resources(_Frozen):
    metal: float
    crystal: float
    deuterium: float


class QueueItem(_Frozen):
    queue: str
    planet_id: int
    item: str
    level_or_amount: int
    finishes_at: str
    finishes_in_s: float


class PlanetState(_Frozen):
    id: int
    coords: str
    resources: Resources
    storage_capacity: Resources | None = None
    buildings: dict[str, int]
    ships: dict[str, int]
    defenses: dict[str, int]


class FleetSlots(_Frozen):
    fleets_used: int
    fleets_max: int
    expeditions_used: int
    expeditions_max: int


class ThreatView(_Frozen):
    """An incoming hostile fleet as of the last tick; `seconds_to_impact` is server-relative."""

    fleet_id: int
    kind: str
    origin: str | None
    target: str | None
    arrival_at: str
    seconds_to_impact: float
    ship_count: int | None


class CensusEntry(_Frozen):
    """One ship type of the whole fleet; `in_flight` is None when the movements were unreadable."""

    planet: int
    in_flight: int | None
    total: int


class StateView(_Frozen):
    planets: tuple[PlanetState, ...]
    research: dict[str, int]
    queues: tuple[QueueItem, ...]
    fleet: FleetSlots | None
    fleet_events: tuple[str, ...] = ()
    threats: tuple[ThreatView, ...] = ()
    fleet_census: dict[str, CensusEntry] | None = None


class HeadWaitView(_Frozen):
    planet_id: int
    queue: str
    item: str
    level: int
    reason: str
    cost: Resources | None
    stock: Resources
    missing: Resources | None
    requirements: dict[str, int]


class StartedView(_Frozen):
    planet_id: int
    item: str
    level_or_amount: int
    kind: str


class PlanView(_Frozen):
    plan_line: str | None
    waits: tuple[HeadWaitView, ...]
    started_last_tick: tuple[StartedView, ...]
    expeditions_used: int | None
    expeditions_max: int | None


class HealthView(_Frozen):
    last_tick_at: str | None
    last_tick_age_s: float | None
    tick_duration_s: float | None
    outcome: str
    error: str | None
    session: str
    failed_recoveries: int
    started_at: str
    defense_mode: str
    version: str
    message: str


class TickData(_Frozen):
    """What a good tick learned; a failing tick leaves the previous one in place."""

    state: StateView
    plan: PlanView
    metrics_today: dict[str, object] | None


class Snapshot(_Frozen):
    """The end of one tick (epoch seconds in `taken_at`); `data` is None until a tick succeeds."""

    taken_at: float
    tick_duration_s: float
    outcome: str
    error: str | None
    failed_recoveries: int
    data: TickData | None

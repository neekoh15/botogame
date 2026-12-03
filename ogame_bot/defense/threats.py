"""Pure classifier: which events in a snapshot are threats to us, and which are our landings."""

from collections.abc import Iterable

from ogame_bot.defense.model import Threat, ThreatKind
from ogame_bot.game.contracts import Coords, EventSnapshot, FleetEvent, Mission

_KIND_BY_MISSION = {
    Mission.ATTACK: ThreatKind.ATTACK,
    Mission.UNION_ATTACK: ThreatKind.UNION_ATTACK,
    Mission.ESPIONAGE: ThreatKind.ESPIONAGE,
    Mission.MISSILE_ATTACK: ThreatKind.MISSILE,
    Mission.DESTROY: ThreatKind.OTHER,
}


def _spot(coords: Coords) -> tuple[int, int, int]:
    """Planet and moon at the same position are the same place for defense."""
    return (coords.galaxy, coords.system, coords.position)


def _aimed_at(event: FleetEvent, spots: set[tuple[int, int, int]]) -> bool:
    return event.target is not None and _spot(event.target) in spots


def _threat_kind(event: FleetEvent) -> ThreatKind | None:
    kind = _KIND_BY_MISSION.get(event.mission) if event.mission is not None else None
    if kind is None and event.hostile:
        return ThreatKind.OTHER
    return kind


def find_threats(snapshot: EventSnapshot, home: Iterable[Coords]) -> tuple[Threat, ...]:
    """Hostile or attack-type fleets heading to one of `home`, sorted by arrival."""
    spots = {_spot(c) for c in home}
    threats = []
    for event in snapshot.events:
        if event.is_return or not _aimed_at(event, spots):
            continue
        kind = _threat_kind(event)
        if kind is None:
            continue
        threats.append(
            Threat(
                fleet_id=event.fleet_id,
                kind=kind,
                origin=event.origin,
                target=event.target,
                arrival=event.arrival,
                observed_server_time=snapshot.server_time,
                seconds_to_impact=float(event.arrival - snapshot.server_time),
                ship_count=event.ship_count,
            )
        )
    return tuple(sorted(threats, key=lambda t: (t.arrival, t.fleet_id)))


def own_landings(snapshot: EventSnapshot, home: Iterable[Coords]) -> tuple[FleetEvent, ...]:
    """Our own fleets returning to one of `home`, sorted by arrival."""
    spots = {_spot(c) for c in home}
    landings = [e for e in snapshot.events if e.is_return and not e.hostile and _aimed_at(e, spots)]
    return tuple(sorted(landings, key=lambda e: (e.arrival, e.fleet_id)))

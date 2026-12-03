"""Pure classifier: which events in a snapshot are threats to us, and which are our landings."""

import logging
from collections.abc import Iterable

from ogame_bot.defense.model import Threat, ThreatKind
from ogame_bot.game.contracts import Coords, EventSnapshot, FleetEvent, Mission

logger = logging.getLogger(__name__)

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


def _aimed_at(target: Coords | None, spots: set[tuple[int, int, int]]) -> bool:
    return target is not None and _spot(target) in spots


def _threat_kind(event: FleetEvent) -> ThreatKind | None:
    kind = _KIND_BY_MISSION.get(event.mission) if event.mission is not None else None
    if kind is None and event.hostile:
        return ThreatKind.OTHER
    return kind


def _resolve_target(event: FleetEvent, homes: list[Coords]) -> Coords | None:
    """Target of a hostile row; a missing one falls back to the only home, if there is one."""
    if event.target is None and len(homes) == 1:
        return homes[0]
    return event.target


def _classify(
    event: FleetEvent, target: Coords | None, spots: set[tuple[int, int, int]]
) -> ThreatKind | None:
    """Kind of threat, or None. The event list only shows fleets that involve us, so any
    hostile row counts even when its mission or target is unrecognized."""
    if event.hostile:
        if not _aimed_at(target, spots):
            logger.warning("hostile fleet %s targets no home coords: %s", event.fleet_id, target)
        return _threat_kind(event) or ThreatKind.OTHER
    return _threat_kind(event) if _aimed_at(target, spots) else None


def find_threats(snapshot: EventSnapshot, home: Iterable[Coords]) -> tuple[Threat, ...]:
    """Threats to us in the snapshot, sorted by arrival.

    Return legs are skipped: in OGame a return is never hostile. Hostile outbound rows always
    count; non-hostile rows only when an attack-type mission is aimed at a home spot.
    """
    homes = list(home)
    spots = {_spot(c) for c in homes}
    threats = []
    for event in snapshot.events:
        if event.is_return:
            continue
        target = _resolve_target(event, homes)
        kind = _classify(event, target, spots)
        if kind is None:
            continue
        threats.append(
            Threat(
                fleet_id=event.fleet_id,
                kind=kind,
                origin=event.origin,
                target=target,
                arrival=event.arrival,
                observed_server_time=snapshot.server_time,
                seconds_to_impact=float(event.arrival - snapshot.server_time),
                ship_count=event.ship_count,
            )
        )
    return tuple(sorted(threats, key=lambda t: (t.arrival, t.fleet_id)))


def own_landings(snapshot: EventSnapshot, home: Iterable[Coords]) -> tuple[FleetEvent, ...]:
    """Our return legs landing on one of `home`, sorted by arrival.

    Outbound deploys from another planet are not covered.
    """
    spots = {_spot(c) for c in home}
    landings = [
        e for e in snapshot.events if e.is_return and not e.hostile and _aimed_at(e.target, spots)
    ]
    return tuple(sorted(landings, key=lambda e: (e.arrival, e.fleet_id)))

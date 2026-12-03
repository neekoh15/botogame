import pytest

from ogame_bot.defense.model import ThreatKind
from ogame_bot.defense.threats import find_threats, own_landings
from ogame_bot.game.contracts import Coords, CoordsKind, EventSnapshot, FleetEvent, Mission

HOME = Coords(1, 2, 3)
OTHER = Coords(4, 5, 6)
ENEMY = Coords(9, 9, 9)
NOW = 1000


def _event(fleet_id=1, mission=Mission.ATTACK, target=HOME, arrival=1100, **kw) -> FleetEvent:
    fields = dict(
        fleet_id=fleet_id, mission=mission, origin=ENEMY, target=target,
        arrival=arrival, is_return=False, hostile=True, ship_count=7,
    )  # fmt: skip
    return FleetEvent(**{**fields, **kw})


def _snap(*events) -> EventSnapshot:
    return EventSnapshot(server_time=NOW, events=tuple(events))


def test_attack_on_home_carries_fields_and_server_relative_seconds():
    (t,) = find_threats(_snap(_event()), [HOME])
    assert (t.kind, t.seconds_to_impact, t.observed_server_time) == (ThreatKind.ATTACK, 100, NOW)
    assert (t.origin, t.target, t.ship_count, t.arrival) == (ENEMY, HOME, 7, 1100)


@pytest.mark.parametrize("hostile", [True, False])
@pytest.mark.parametrize(
    ("mission", "kind"),
    [
        (Mission.ESPIONAGE, ThreatKind.ESPIONAGE),
        (Mission.MISSILE_ATTACK, ThreatKind.MISSILE),
        (Mission.UNION_ATTACK, ThreatKind.UNION_ATTACK),
        (Mission.DESTROY, ThreatKind.OTHER),
    ],
)
def test_hostile_mission_kinds_with_or_without_flag(mission, kind, hostile):
    (t,) = find_threats(_snap(_event(mission=mission, hostile=hostile)), [HOME])
    assert t.kind is kind


def test_unknown_mission_hostile_is_other():
    (t,) = find_threats(_snap(_event(mission=None)), [HOME])
    assert t.kind is ThreatKind.OTHER


def test_ignores_other_targets_returns_and_friendly_missions():
    events = [
        _event(2, is_return=True, hostile=False),
        _event(1, target=OTHER, hostile=False),
        _event(3, mission=Mission.TRANSPORT, hostile=False),
        _event(4, mission=Mission.DEPLOY, hostile=False),
        _event(5, mission=Mission.HOLD, hostile=False),
        _event(6, mission=None, hostile=False),
    ]
    assert find_threats(_snap(*events), [HOME]) == ()


def test_moon_target_counts_and_output_sorted_by_arrival():
    moon = Coords(1, 2, 3, CoordsKind.MOON)
    events = [_event(1, arrival=1300), _event(2, target=moon, arrival=1200)]
    assert [t.fleet_id for t in find_threats(_snap(*events), [HOME])] == [2, 1]


def test_own_landings_are_returns_to_home_sorted():
    events = [
        _event(1, is_return=True, hostile=False, arrival=1500),
        _event(2, is_return=True, hostile=False, arrival=1200),
        _event(3, is_return=True, hostile=False, target=OTHER),
        _event(4),
    ]
    assert [e.fleet_id for e in own_landings(_snap(*events), [HOME])] == [2, 1]


def test_hostile_without_target_is_threat_targeting_the_single_home():
    (t,) = find_threats(_snap(_event(target=None)), [HOME])
    assert t.target == HOME


def test_hostile_without_target_keeps_none_with_several_homes():
    (t,) = find_threats(_snap(_event(target=None)), [HOME, OTHER])
    assert t.target is None


def test_hostile_aimed_elsewhere_is_still_a_threat_and_warns(caplog):
    (t,) = find_threats(_snap(_event(target=OTHER)), [HOME])
    assert (t.target, t.kind) == (OTHER, ThreatKind.ATTACK)
    assert "targets no home coords" in caplog.text

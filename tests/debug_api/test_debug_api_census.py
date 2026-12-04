"""/state carries the fleet census: per type planet, in flight and total."""

from ogame_bot.bot_loop import TickReport
from ogame_bot.debug_api.builder import SnapshotBuilder
from ogame_bot.debug_api.store import SnapshotPublisher, SnapshotStore
from ogame_bot.domain.fleet_census import FleetCensus
from ogame_bot.domain.path_runner import TickResult


class _Account:
    planets: dict = {}
    research: dict = {}


def _state(census):
    store = SnapshotStore()
    builder = SnapshotBuilder(_Account(), lambda: None, lambda: None, census=lambda: census)
    report = TickReport(1.0, 1.0, TickResult((), ()), None, None, 0)
    SnapshotPublisher(builder, store).publish(report)
    return store.latest.data.state


def test_state_lists_planet_in_flight_and_total_per_type():
    docked = {1: {"transporterLarge": 36}, 2: {"transporterLarge": 4}}
    entry = _state(FleetCensus(docked, {"transporterLarge": 15})).fleet_census["transporterLarge"]
    assert (entry.planet, entry.in_flight, entry.total) == (40, 15, 55)


def test_state_marks_unknown_in_flight_as_none_and_no_census_as_absent():
    entry = _state(FleetCensus({1: {"explorer": 2}}, None)).fleet_census["explorer"]
    assert (entry.in_flight, entry.total) == (None, 2)
    assert _state(None).fleet_census is None

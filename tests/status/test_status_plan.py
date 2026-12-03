"""The plan line and when it is logged."""

from ogame_bot.planner.contracts import Amounts
from ogame_bot.status.plan import CALCULATING, PlanLogGate, QueueEntry, format_plan

HEARTBEAT = 900.0


def _waiting(missing=None, rate=None, item="Espionaje 4"):
    missing = missing or Amounts(0, 1200, 0)
    return QueueEntry("Investigacion", item, missing=missing, rate=rate)


def test_missing_resources_show_eta_from_the_slowest_resource():
    rate = Amounts(1.0, 1200 / (25 * 60), 0)  # crystal takes 25 minutes, metal 10
    line = format_plan([_waiting(Amounts(600, 1200, 0), rate)])
    assert "~25 min" in line
    assert CALCULATING not in line


def test_gate_logs_first_plan_then_stays_quiet_until_the_heartbeat():
    gate = PlanLogGate(HEARTBEAT)
    entries = [_waiting()]
    assert gate.should_log(entries, 0.0)
    assert not gate.should_log(entries, 60.0)
    assert not gate.should_log(entries, HEARTBEAT - 1)
    assert gate.should_log(entries, HEARTBEAT)
    assert not gate.should_log(entries, HEARTBEAT + 60)


def test_gate_ignores_eta_but_logs_a_real_change():
    gate = PlanLogGate(HEARTBEAT)
    assert gate.should_log([_waiting(Amounts(0, 1200, 0), None)], 0.0)
    assert not gate.should_log([_waiting(Amounts(0, 900, 0), Amounts(0, 1, 0))], 60.0)
    assert gate.should_log([_waiting(Amounts(0, 900, 0), item="Espionaje 5")], 120.0)
    # a missing amount crossing into affordable is a change
    assert gate.should_log([_waiting(Amounts(40, 900, 0), item="Espionaje 5")], 180.0)
    assert gate.should_log([_waiting(Amounts(0, 900, 0), item="Espionaje 5")], 240.0)
    started = QueueEntry("Investigacion", "Espionaje 5", finishes_at=9.0)
    assert gate.should_log([started], 300.0)

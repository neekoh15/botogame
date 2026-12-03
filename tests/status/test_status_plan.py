"""The plan line and when it is logged."""

import re

from ogame_bot.planner.contracts import Amounts
from ogame_bot.status.plan import CALCULATING, PlanLogGate, QueueEntry, format_plan

HEARTBEAT = 900.0


def _waiting(missing=None, rate=None, item="Espionaje 4"):
    missing = missing or Amounts(0, 1200, 0)
    return QueueEntry("Investigacion", item, missing=missing, rate=rate)


def test_busy_queue_shows_item_level_and_finish_time():
    entry = QueueEntry("Edificios", "Fabrica de robots 3", finishes_at=1_700_000_000.0)
    line = format_plan([entry])
    assert re.fullmatch(
        r"Plan: Edificios -> Fabrica de robots 3 \(en curso, termina \d\d:\d\d\)", line
    )


def test_missing_resources_show_per_resource_amounts_and_calculating_without_a_rate():
    line = format_plan([_waiting(Amounts(50, 1200, 0))])
    assert "Espionaje 4 (faltan 50 metal, 1.200 cristal, calculando)" in line


def test_missing_resources_show_eta_from_the_slowest_resource():
    rate = Amounts(1.0, 1200 / (25 * 60), 0)  # crystal takes 25 minutes, metal 10
    line = format_plan([_waiting(Amounts(600, 1200, 0), rate)])
    assert "~25 min" in line
    assert CALCULATING not in line


def test_missing_resource_with_no_income_says_so():
    line = format_plan([_waiting(Amounts(0, 0, 5), Amounts(1, 1, 0))])
    assert "sin ingresos de deuterio" in line


def test_idle_queue_says_why_and_entries_join_in_order():
    entries = [
        QueueEntry("Astillero", text="sin orden (cargueros desde Astrofisica 1)"),
        QueueEntry("Expediciones", text="esperando Astrofisica 1"),
    ]
    assert format_plan(entries) == (
        "Plan: Astillero -> sin orden (cargueros desde Astrofisica 1)"
        " | Expediciones -> esperando Astrofisica 1"
    )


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

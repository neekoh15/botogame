"""Expedition ledger: fill against the sent capacity, and never recording a report twice."""

import pytest

from ogame_bot.game.messages import ExpeditionOutcome, ExpeditionReport
from ogame_bot.metrics.ledger import ExpeditionLedger, LedgerState, SentRecord
from ogame_bot.metrics.store import JsonStateStore

SENT = SentRecord(sent_at=1.0, ships={"203": 10}, capacity=250_000)


def _resources(report_id: str, metal: int) -> ExpeditionReport:
    return ExpeditionReport(report_id, ExpeditionOutcome.RESOURCES, metal=metal)


def test_resource_report_gets_fill_and_full_flag_from_the_sent_capacity():
    ledger = ExpeditionLedger()
    ledger.note_sent(SENT)
    ledger.note_sent(SentRecord(2.0, {"203": 1}, 1000))
    half, full = ledger.record([_resources("11", 125_000), _resources("12", 1000)], now=5.0)
    assert (half.fill, half.cargo_full) == (0.5, False)
    assert (full.fill, full.cargo_full) == (1.0, True)
    assert half.to_dict()["capacity"] == 250_000


def test_report_without_a_known_send_or_without_resources_has_no_fill():
    ledger = ExpeditionLedger()
    ledger.note_sent(SENT)
    nothing = ExpeditionReport("20", ExpeditionOutcome.NOTHING)
    [first, second] = ledger.record([nothing, _resources("21", 500)], now=5.0)
    assert first.fill is None and first.cargo_full is None
    assert second.sent is None and second.fill is None


def test_a_report_is_recorded_once_even_across_a_restart(tmp_path):
    store = JsonStateStore(tmp_path / "state.json")
    ledger = ExpeditionLedger()
    ledger.note_sent(SENT)
    assert len(ledger.record([_resources("30", 100)], now=1.0)) == 1
    assert ledger.record([_resources("30", 100)], now=2.0) == []
    store.save(ledger.state)

    restarted = ExpeditionLedger(store.load())
    assert (
        restarted.record([_resources("30", 100), _resources("31", 5)], now=3.0)[0].report.report_id
        == "31"
    )


def test_pending_sends_survive_a_restart(tmp_path):
    store = JsonStateStore(tmp_path / "state.json")
    ledger = ExpeditionLedger()
    ledger.note_sent(SENT)
    store.save(ledger.state)
    assert ExpeditionLedger(store.load()).has_pending


@pytest.mark.parametrize("content", ["not json", '{"seen": 5}', '{"pending": [{"sent_at": 1}]}'])
def test_unreadable_state_starts_empty(tmp_path, content):
    path = tmp_path / "state.json"
    path.write_text(content, encoding="utf-8")
    assert JsonStateStore(path).load() == LedgerState()

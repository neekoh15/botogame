"""Daily totals: queue time split by state, day rollover and the partial day on shutdown."""

from datetime import date, datetime

from ogame_bot.domain.queue_status import QueueState, QueueStatus
from ogame_bot.game.messages import ExpeditionOutcome, ExpeditionReport
from ogame_bot.metrics.days import DailyAccumulator
from ogame_bot.metrics.ledger import ExpeditionRecord
from ogame_bot.planner.states import Amounts, QueueKind


class FakeWriter:
    def __init__(self) -> None:
        self.written: list[tuple[date, dict, bool]] = []

    def write(self, day, report, *, partial):
        self.written.append((day, dict(report), partial))


def _at(day: int, hour: int, minute: int = 0) -> float:
    return datetime(2026, 12, day, hour, minute).timestamp()


def _status(queue: QueueKind, state: QueueState) -> QueueStatus:
    return QueueStatus(1, queue, state)


def test_interval_is_split_between_states_of_the_previous_tick():
    writer = FakeWriter()
    daily = DailyAccumulator(writer, _at(3, 10))
    daily.advance(_at(3, 10), [_status(QueueKind.BUILDING, QueueState.BUSY)])
    daily.advance(_at(3, 10, 6), [_status(QueueKind.BUILDING, QueueState.IDLE_RESOURCES)])
    daily.advance(_at(3, 10, 10), [])
    building = daily.totals.report()["queues"]["building"]
    assert building["busy_pct"] == 60.0
    assert building["idle_resources_pct"] == 40.0
    assert building["idle_other_pct"] == 0.0


def test_rollover_writes_the_finished_day_only_and_starts_fresh():
    writer = FakeWriter()
    daily = DailyAccumulator(writer, _at(3, 23, 55))
    busy = [_status(QueueKind.RESEARCH, QueueState.BUSY)]
    daily.advance(_at(3, 23, 55), busy)
    daily.totals.sent = 2
    daily.advance(_at(4, 0, 5), busy)  # 5 min on the 3rd, 5 min on the 4th

    [(day, report, partial)] = writer.written
    assert day == date(2026, 12, 3) and partial is False
    assert report["queues"]["research"]["observed_seconds"] == 300
    assert report["expeditions"]["sent"] == 2
    assert daily.totals.day == date(2026, 12, 4)
    assert daily.totals.report()["queues"]["research"]["observed_seconds"] == 300
    assert daily.totals.sent == 0


def test_clean_shutdown_writes_the_partial_day():
    writer = FakeWriter()
    daily = DailyAccumulator(writer, _at(3, 10))
    daily.advance(_at(3, 10), [_status(QueueKind.SHIPYARD, QueueState.IDLE_OTHER)])
    daily.close(_at(3, 10, 2))
    [(day, report, partial)] = writer.written
    assert day == date(2026, 12, 3) and partial is True
    assert report["queues"]["shipyard"]["idle_other_pct"] == 100.0


def test_a_long_gap_is_not_attributed_to_any_state():
    daily = DailyAccumulator(FakeWriter(), _at(3, 10))
    daily.advance(_at(3, 10), [_status(QueueKind.BUILDING, QueueState.BUSY)])
    daily.advance(_at(3, 14), [])  # the PC slept
    assert daily.totals.report()["queues"] == {}


def test_expedition_and_spend_totals_and_missing_income():
    daily = DailyAccumulator(FakeWriter(), _at(3, 10))
    report = ExpeditionReport("1", ExpeditionOutcome.RESOURCES, metal=900, crystal=100)
    daily.totals.add_expedition(ExpeditionRecord(report, 0.0, None, 0.5, False))
    daily.totals.add_expedition(
        ExpeditionRecord(ExpeditionReport("2", ExpeditionOutcome.NOTHING), 0.0, None, None, None)
    )
    daily.totals.add_spend("ships", Amounts(10, 5, 0))
    daily.totals.add_spend("ships", Amounts(1, 0, 0))
    summary = daily.totals.report()
    assert summary["expeditions"]["outcomes"] == {"resources": 1, "nothing": 1}
    assert summary["expeditions"]["found"]["metal"] == 900
    assert summary["expeditions"]["avg_fill_pct"] == 50.0
    assert summary["spend"]["ships"] == {"metal": 11, "crystal": 5, "deuterium": 0}
    assert summary["income_from_mines"] is None


def test_a_failed_day_write_still_rolls_the_day_over():
    class Broken(FakeWriter):
        def write(self, day, report, *, partial):
            raise OSError("disk full")

    daily = DailyAccumulator(Broken(), _at(3, 23, 55))
    busy = [_status(QueueKind.RESEARCH, QueueState.BUSY)]
    daily.advance(_at(3, 23, 55), busy)
    daily.advance(_at(4, 0, 5), busy)
    assert daily.totals.day == date(2026, 12, 4)
    assert daily.totals.report()["queues"]["research"]["observed_seconds"] == 300

"""MetricsRecorder: raw lines, expedition recording, spend, and surviving its own failures."""

import asyncio
from datetime import datetime

from ogame_bot.domain.expeditions import ExpeditionPlan, SentExpedition
from ogame_bot.domain.path_runner import ExecutedOrder, TickResult
from ogame_bot.domain.queue_status import QueueState, QueueStatus
from ogame_bot.game.contracts import Coords, CoordsKind
from ogame_bot.game.errors import GameError
from ogame_bot.game.messages import ExpeditionOutcome, ExpeditionReport, ParsedMessages
from ogame_bot.metrics.days import DailyAccumulator
from ogame_bot.metrics.ledger import ExpeditionLedger, LedgerState
from ogame_bot.metrics.recorder import MetricsRecorder
from ogame_bot.planner.contracts import Amounts, Job, QueueKind, StepRef, UniverseParams
from ogame_bot.planner.files.formulas_file import DEFAULT_FORMULAS_PATH, load_rules

RULES = load_rules(DEFAULT_FORMULAS_PATH, UniverseParams())
NOW = datetime(2026, 12, 3, 10, 0).timestamp()
SHIP = 203  # large cargo
TARGET = Coords(1, 2, 16, CoordsKind.PLANET)


class Lines:
    def __init__(self) -> None:
        self.records: list[dict] = []

    def write(self, record):
        self.records.append(dict(record))


class Store:
    def __init__(self) -> None:
        self.saved: LedgerState | None = None

    def save(self, state):
        self.saved = state


class Daily:
    def write(self, day, report, *, partial):
        pass


class Reports:
    def __init__(self, *batches: ParsedMessages | Exception) -> None:
        self._batches = list(batches)
        self.fetches = 0

    async def fetch(self):
        self.fetches += 1
        batch = self._batches.pop(0)
        if isinstance(batch, Exception):
            raise batch
        return batch


def _recorder(reports, *, ledger=None):
    ticks, expeditions, store = Lines(), Lines(), Store()
    recorder = MetricsRecorder(
        rules=RULES,
        cargo_of=lambda ship: 25_000,
        reports=reports,
        ticks=ticks,
        expeditions=expeditions,
        ledger=ledger or ExpeditionLedger(),
        store=store,
        daily=DailyAccumulator(Daily(), NOW),
    )
    return recorder, ticks, expeditions, store


def _result() -> TickResult:
    ref = StepRef("planet-1", "b1")
    job = Job(ref, 0, "metalMine", 1, 3, Amounts(60, 15, 0), 30.0)
    order = ExecutedOrder(1, "transporterSmall", 2)
    queues = (QueueStatus(1, QueueKind.BUILDING, QueueState.BUSY),)
    return TickResult((order,), (job,), queues)


def _sent(count: int = 2) -> SentExpedition:
    return SentExpedition(ExpeditionPlan({SHIP: count}), TARGET)


def test_tick_line_has_queue_states_and_spend_by_category():
    recorder, ticks, _, _ = _recorder(Reports(ParsedMessages(())))
    asyncio.run(recorder.after_tick(NOW, _result(), [_sent()]))
    [line] = ticks.records
    assert line["queues"] == [{"planet": 1, "queue": "building", "state": "busy"}]
    assert line["spend"]["building"]["metal"] == 60
    assert line["spend"]["ships"]["metal"] > 0  # the standing cargo order is priced from rules
    assert line["expeditions_sent"] == 1


def test_returning_report_is_recorded_with_fill_from_what_was_sent_and_not_twice():
    report = ExpeditionReport("55", ExpeditionOutcome.RESOURCES, metal=25_000)
    reports = Reports(ParsedMessages(()), ParsedMessages((report,)), ParsedMessages((report,)))
    recorder, _, expeditions, store = _recorder(reports)
    asyncio.run(recorder.after_tick(NOW, _result(), [_sent(2)]))  # capacity 50,000
    asyncio.run(recorder.after_tick(NOW + 400, _result(), []))
    asyncio.run(recorder.after_tick(NOW + 800, _result(), []))
    [line] = expeditions.records
    assert line["outcome"] == "resources"
    assert line["fill"] == 0.5 and line["cargo_full"] is False
    assert recorder._daily.totals.outcomes == {"resources": 1}
    assert store.saved is not None and store.saved.seen == ["55"]


def test_first_read_with_empty_state_is_a_baseline_not_a_record():
    old = ExpeditionReport("5", ExpeditionOutcome.RESOURCES, metal=10)
    new = ExpeditionReport("6", ExpeditionOutcome.RESOURCES, metal=20)
    reports = Reports(ParsedMessages((old,)), ParsedMessages((old, new)))
    recorder, _, expeditions, store = _recorder(reports)
    asyncio.run(recorder.after_tick(NOW, _result(), [_sent()]))
    assert expeditions.records == [] and store.saved.seen == ["5"]
    asyncio.run(recorder.after_tick(NOW + 400, _result(), []))
    assert [r["report_id"] for r in expeditions.records] == ["6"]


def test_baseline_waits_for_the_first_successful_read_of_an_empty_ledger():
    old = ExpeditionReport("5", ExpeditionOutcome.RESOURCES, metal=10)
    reports = Reports(GameError("boom"), ParsedMessages((old,)))
    recorder, _, expeditions, store = _recorder(reports)
    asyncio.run(recorder.after_tick(NOW, _result(), []))
    asyncio.run(recorder.after_tick(NOW + 60, _result(), []))  # too soon: no retry
    assert reports.fetches == 1
    asyncio.run(recorder.after_tick(NOW + 400, _result(), []))
    assert reports.fetches == 2
    assert expeditions.records == [] and store.saved.seen == ["5"]


def test_failing_report_read_never_breaks_the_tick_and_later_steps_still_run():
    recorder, ticks, _, _ = _recorder(Reports(GameError("boom")))
    asyncio.run(recorder.after_tick(NOW, _result(), []))
    assert len(ticks.records) == 1


def test_unexpected_failures_in_every_step_are_swallowed():
    class Exploding(Lines):
        def write(self, record):
            raise OSError("disk full")

    recorder, _, _, _ = _recorder(Reports(RuntimeError("x")))
    recorder._ticks = Exploding()
    asyncio.run(recorder.after_tick(NOW, _result(), [_sent()]))
    recorder.close(NOW + 60)


def test_reports_are_not_polled_when_nothing_is_waiting():
    reports = Reports(ParsedMessages(()), ParsedMessages(()))
    recorder, _, _, _ = _recorder(reports)
    asyncio.run(recorder.after_tick(NOW, _result(), []))  # first read
    asyncio.run(recorder.after_tick(NOW + 600, _result(), []))  # nothing pending
    assert reports.fetches == 1
    asyncio.run(recorder.after_tick(NOW + 1200, _result(), [_sent()]))
    asyncio.run(recorder.after_tick(NOW + 1800, _result(), []))  # pending and due
    assert reports.fetches == 2

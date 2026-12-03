"""Wiring of the measurements: recorder, daily accumulator and their files."""

import time

from ogame_bot.config import Settings
from ogame_bot.game.client import PageGameClient
from ogame_bot.game.contracts import Catalog
from ogame_bot.game.messages import ExpeditionReportReader
from ogame_bot.metrics.days import DailyAccumulator
from ogame_bot.metrics.ledger import ExpeditionLedger
from ogame_bot.metrics.recorder import MetricsRecorder
from ogame_bot.metrics.store import DailyFileWriter, JsonlWriter, JsonStateStore
from ogame_bot.planner.contracts import GameRules


def build_metrics(
    settings: Settings, client: PageGameClient, catalog: Catalog, rules: GameRules, home_id: int
) -> tuple[MetricsRecorder, DailyAccumulator]:
    """Wire the measurements: raw lines, the report-id state, daily files and the report reader.
    The accumulator is returned too: the debug API reads today's totals from it."""
    store = JsonStateStore(settings.metrics_state_file)

    def cargo_of(ship_id: int) -> int:
        spec = rules.items.get(catalog.resolve(ship_id).key)
        return spec.cargo if spec is not None else 0

    daily = DailyAccumulator(DailyFileWriter(settings.daily_dir), time.time())
    recorder = MetricsRecorder(
        rules=rules,
        cargo_of=cargo_of,
        reports=ExpeditionReportReader(client, home_id),
        ticks=JsonlWriter(settings.ticks_log),
        expeditions=JsonlWriter(settings.expeditions_log),
        ledger=ExpeditionLedger(store.load()),
        store=store,
        daily=daily,
    )
    return recorder, daily

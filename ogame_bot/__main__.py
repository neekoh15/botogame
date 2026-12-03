"""Entry point: start the session, enter the universe and supervise it until Ctrl+C."""

import argparse
import asyncio
import logging
import signal
import sys
import time
from pathlib import Path

from ogame_bot.bot_loop import BotLoop, queue_ends
from ogame_bot.config import ConfigError, Settings, load_settings
from ogame_bot.domain.account import Account
from ogame_bot.domain.expeditions import ExpeditionDispatcher, ExpeditionPolicy
from ogame_bot.domain.factory import AccountWiring, load_account, load_checked_allocation
from ogame_bot.domain.income import NullIncome
from ogame_bot.domain.live_fleet import LiveFleetPort
from ogame_bot.domain.live_port import LiveGamePort
from ogame_bot.domain.path_runner import AccountRunner
from ogame_bot.domain.progress_store import JsonProgressRecorder, progress_file_for
from ogame_bot.domain.standing import ASTROPHYSICS, CargoStandingOrder
from ogame_bot.game.catalog import load_catalog
from ogame_bot.game.client import PageGameClient
from ogame_bot.game.contracts import Catalog
from ogame_bot.game.messages import ExpeditionReportReader
from ogame_bot.gameforge import AccountNotFoundError, NotAuthenticatedError, WrongUniverseError
from ogame_bot.instance_lock import InstanceLock, lock_file_for
from ogame_bot.metrics.days import DailyAccumulator
from ogame_bot.metrics.ledger import ExpeditionLedger
from ogame_bot.metrics.recorder import MetricsRecorder
from ogame_bot.metrics.store import DailyFileWriter, JsonlWriter, JsonStateStore
from ogame_bot.planner.contracts import GameRules, UniverseParams
from ogame_bot.planner.files.formulas_file import DEFAULT_FORMULAS_PATH, load_rules
from ogame_bot.reload_policy import EXIT_FATAL, EXIT_LOCKED
from ogame_bot.reload_process import launch_bot, make_change_detector
from ogame_bot.reload_supervisor import ReloadSupervisor
from ogame_bot.session import SessionManager
from ogame_bot.status.fleet_probe import FleetStatusProbe
from ogame_bot.status.names import spanish_names
from ogame_bot.status.reporter import PlanReporter

log = logging.getLogger("ogame_bot")

PATHS_DIR = Path(__file__).resolve().parents[1] / "paths"
MANIFEST_FILE_NAME = "account.toml"
LOG_FORMAT = "%(asctime)s %(levelname)s %(message)s"


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ogame_bot",
        description="OGame bot: controls your Chrome profile and keeps the session alive.",
    )
    parser.add_argument(
        "--reload",
        action="store_true",
        help="restart the bot when code or paths change, and relaunch it if it crashes",
    )
    return parser


def _build_bot(settings: Settings, session: SessionManager) -> BotLoop:
    """Wire the real objects: client, account (restored from progress), runner, expeditions."""
    client = PageGameClient(lambda: session.page, session.lock, settings.universe.base_url)
    catalog = load_catalog()
    rules = load_rules(DEFAULT_FORMULAS_PATH, UniverseParams())
    wiring = AccountWiring(
        rules, catalog, lambda planet_id: LiveGamePort(client, catalog, planet_id), NullIncome()
    )
    manifest_file = PATHS_DIR / settings.universe.label / MANIFEST_FILE_NAME
    account = load_account(manifest_file, wiring)
    recorder = JsonProgressRecorder(progress_file_for(manifest_file))
    recorder.restore_into(account)
    home_id = account.research_planet_id
    fleet = FleetStatusProbe(LiveFleetPort(client, catalog, home_id))
    allocation = load_checked_allocation(manifest_file, wiring)
    runner = AccountRunner(account, recorder, standing=[CargoStandingOrder(fleet, allocation)])
    dispatcher = ExpeditionDispatcher(
        fleet,
        ExpeditionPolicy(),
        account.planet(home_id).coords,
        catalog,
        astrophysics_level=lambda: _research_level(account, ASTROPHYSICS),
    )
    metrics = _build_metrics(settings, client, catalog, rules, home_id)
    plan_status = PlanReporter(account, spanish_names(), fleet.slots)
    return BotLoop(
        runner,
        dispatcher,
        session,
        lambda: queue_ends(account),
        metrics=metrics,
        plan_status=plan_status,
    )


def _research_level(account: Account, key: str) -> int:
    """Account research level of `key`; 0 before the first refresh or when never researched."""
    research = account.research.get(key)
    return research.level if research is not None else 0


def _build_metrics(
    settings: Settings, client: PageGameClient, catalog: Catalog, rules: GameRules, home_id: int
) -> MetricsRecorder:
    """Wire the measurements: raw lines, the report-id state, daily files and the report reader."""
    store = JsonStateStore(settings.metrics_state_file)

    def cargo_of(ship_id: int) -> int:
        spec = rules.items.get(catalog.resolve(ship_id).key)
        return spec.cargo if spec is not None else 0

    return MetricsRecorder(
        rules=rules,
        cargo_of=cargo_of,
        reports=ExpeditionReportReader(client, home_id),
        ticks=JsonlWriter(settings.ticks_log),
        expeditions=JsonlWriter(settings.expeditions_log),
        ledger=ExpeditionLedger(store.load()),
        store=store,
        daily=DailyAccumulator(DailyFileWriter(settings.daily_dir), time.time()),
    )


def _cancel_on_stop_signals(task: asyncio.Task[None]) -> None:
    """Turn SIGTERM/SIGINT/SIGBREAK into a cancel of the main task so the cleanup runs."""
    loop = asyncio.get_running_loop()
    stopping = False

    def on_signal(*_: object) -> None:
        nonlocal stopping
        if stopping:  # a second signal must not cancel the cleanup already running
            return
        stopping = True
        loop.call_soon_threadsafe(task.cancel)

    names = ("SIGINT", "SIGTERM", "SIGBREAK")
    for number in [getattr(signal, name) for name in names if hasattr(signal, name)]:
        signal.signal(number, on_signal)


async def _run(settings: Settings) -> None:
    task = asyncio.current_task()
    if task is not None:
        _cancel_on_stop_signals(task)
    session = SessionManager(settings)
    try:
        await session.start()
        await session.ensure_session()
        await _build_bot(settings, session).run()
    finally:
        await session.close()


def _configure_logging(log_file: Path) -> None:
    log_file.parent.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format=LOG_FORMAT,
        handlers=[logging.StreamHandler(), logging.FileHandler(log_file, encoding="utf-8")],
    )


def _supervise() -> int:
    """Run the bot as a child process that restarts on code changes and after crashes."""
    settings = load_settings()
    _configure_logging(settings.log_file)
    supervisor = ReloadSupervisor(launch_bot, make_change_detector(), time.monotonic, time.sleep)
    return supervisor.run()


def _run_bot() -> int:
    settings = load_settings()
    _configure_logging(settings.log_file)
    lock = InstanceLock(lock_file_for(settings.profile_dir))
    if not lock.acquire():
        log.error("Ya hay un bot corriendo con este perfil")
        return EXIT_LOCKED
    try:
        asyncio.run(_run(settings))
    finally:
        lock.release()
    return 0


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        if args.reload:
            return _supervise()
        return _run_bot()
    except (KeyboardInterrupt, asyncio.CancelledError):
        log.info("Detenido por el usuario")
    except (
        ConfigError,
        NotAuthenticatedError,
        AccountNotFoundError,
        WrongUniverseError,
    ) as error:
        log.error("%s", error)
        return EXIT_FATAL
    return 0


if __name__ == "__main__":
    sys.exit(main())

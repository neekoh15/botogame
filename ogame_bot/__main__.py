"""Entry point: start the session, enter the universe and supervise it until Ctrl+C."""

import argparse
import asyncio
import logging
import signal
import sys
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ogame_bot.auto_wiring import wire_auto_rules
from ogame_bot.bot_loop import BotLoop, queue_ends
from ogame_bot.config import DEBUG_API_DISABLED, ConfigError, Settings, load_settings
from ogame_bot.defense.live import DumpFile, LiveEventSource
from ogame_bot.defense.model import Threat
from ogame_bot.defense.watch import ThreatWatch
from ogame_bot.domain.account import Account
from ogame_bot.domain.allocation import AllocationConfig
from ogame_bot.domain.expeditions import ExpeditionDispatcher, ExpeditionPolicy
from ogame_bot.domain.factory import AccountWiring, load_account, load_checked_allocation
from ogame_bot.domain.income import NullIncome
from ogame_bot.domain.live_fleet import LiveFleetPort
from ogame_bot.domain.live_port import LiveGamePort
from ogame_bot.domain.manifest import load_auto_config
from ogame_bot.domain.path_runner import AccountRunner
from ogame_bot.domain.progress_store import JsonProgressRecorder, progress_file_for
from ogame_bot.domain.standing import ASTROPHYSICS, CargoStandingOrder
from ogame_bot.game.catalog import load_catalog
from ogame_bot.game.client import PageGameClient
from ogame_bot.game.contracts import Catalog
from ogame_bot.game.messages import ExpeditionReportReader
from ogame_bot.game.models import FleetStatus
from ogame_bot.gameforge import AccountNotFoundError, NotAuthenticatedError, WrongUniverseError
from ogame_bot.instance_lock import InstanceLock, lock_file_for
from ogame_bot.metrics.alerts import AlertJournal
from ogame_bot.metrics.days import DailyAccumulator
from ogame_bot.metrics.ledger import ExpeditionLedger
from ogame_bot.metrics.recorder import MetricsRecorder
from ogame_bot.metrics.store import DailyFileWriter, JsonlWriter, JsonStateStore
from ogame_bot.planner.contracts import GameRules, UniverseParams
from ogame_bot.planner.errors import DataFileError
from ogame_bot.planner.files.formulas_file import DEFAULT_FORMULAS_PATH, load_rules
from ogame_bot.reload_policy import EXIT_FATAL, EXIT_LOCKED
from ogame_bot.reload_process import launch_bot, make_change_detector
from ogame_bot.reload_supervisor import ReloadSupervisor
from ogame_bot.session import SessionManager
from ogame_bot.status.fleet_probe import FleetStatusProbe
from ogame_bot.status.names import spanish_names
from ogame_bot.status.reporter import PlanReporter
from ogame_bot.universe_params import CACHE_FILE_NAME as SERVER_DATA_CACHE_NAME
from ogame_bot.universe_params import fetch_server_data, resolve_universe_params

if TYPE_CHECKING:  # fastapi/uvicorn are imported lazily: a reload may run without them
    from ogame_bot.debug_api.wiring import DebugApi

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


@dataclass(frozen=True)
class _AccountParts:
    """What the account wiring gives the loop wiring."""

    client: PageGameClient
    catalog: Catalog
    rules: GameRules
    account: Account
    recorder: JsonProgressRecorder
    fleet: FleetStatusProbe
    allocation: AllocationConfig


def _build_account(
    settings: Settings, session: SessionManager, universe: UniverseParams
) -> _AccountParts:
    """Wire the game side: client, account (restored from progress), fleet probe, allocation."""
    client = PageGameClient(lambda: session.page, session.lock, settings.universe.base_url)
    catalog = load_catalog()
    rules = load_rules(DEFAULT_FORMULAS_PATH, universe)
    wiring = AccountWiring(
        rules, catalog, lambda planet_id: LiveGamePort(client, catalog, planet_id), NullIncome()
    )
    manifest_file = PATHS_DIR / settings.universe.label / MANIFEST_FILE_NAME
    account = load_account(manifest_file, wiring)
    wire_auto_rules(account, load_auto_config(manifest_file), rules)
    recorder = JsonProgressRecorder(progress_file_for(manifest_file))
    recorder.restore_into(account)
    fleet = FleetStatusProbe(LiveFleetPort(client, catalog, account.research_planet_id))
    allocation = load_checked_allocation(manifest_file, wiring)
    return _AccountParts(client, catalog, rules, account, recorder, fleet, allocation)


def _build_runner(parts: _AccountParts, cargo: CargoStandingOrder) -> AccountRunner:
    return AccountRunner(parts.account, parts.recorder, standing=[cargo], vetoes=[cargo])


def _build_bot(
    settings: Settings, session: SessionManager, universe: UniverseParams
) -> tuple[BotLoop, "DebugApi | None"]:
    """Wire the real objects: the account side, then runner, expeditions, metrics and the loop."""
    parts = _build_account(settings, session, universe)
    account, fleet, catalog = parts.account, parts.fleet, parts.catalog
    home_id = account.research_planet_id
    cargo = CargoStandingOrder(parts.fleet, parts.allocation)
    runner = _build_runner(parts, cargo)
    dispatcher = ExpeditionDispatcher(
        fleet,
        ExpeditionPolicy(),
        account.planet(home_id).coords,
        catalog,
        astrophysics_level=lambda: _research_level(account, ASTROPHYSICS),
    )
    metrics, daily = _build_metrics(settings, parts.client, catalog, parts.rules, home_id)
    watch = _build_defense(settings, parts.client, account)
    api = _load_debug_api(
        settings, account, lambda: fleet.last, lambda: daily.totals.report(), lambda: watch.threats
    )
    bot = BotLoop(
        runner,
        dispatcher,
        session,
        lambda: queue_ends(account),
        metrics=metrics,
        plan_status=PlanReporter(
            account, spanish_names(), fleet.slots, cargo_priority=lambda: cargo.priority
        ),
        publisher=api.publisher if api is not None else None,
        defense=watch,
    )
    return bot, api


def _build_defense(settings: Settings, client: PageGameClient, account: Account) -> ThreatWatch:
    """The detect-only defense: it reads events and writes the alert journal, nothing else."""
    return ThreatWatch(
        LiveEventSource(client),
        lambda: [planet.coords for planet in account.planets.values()],
        settings.defense,
        AlertJournal(JsonlWriter(settings.alerts_log)),
        DumpFile(settings.log_file.parent),
    )


def _load_debug_api(
    settings: Settings,
    account: Account,
    fleet_status: Callable[[], FleetStatus | None],
    metrics_today: Callable[[], dict[str, Any]],
    threats: Callable[[], Sequence[Threat]] = lambda: (),
) -> "DebugApi | None":
    """The debug API, or None when it is off or fastapi/uvicorn are not installed (a reload does
    not re-sync the venv): the bot then runs without it."""
    if settings.debug_api_port == DEBUG_API_DISABLED:
        return None
    try:
        from ogame_bot.debug_api.wiring import build_debug_api
    except ImportError:
        log.warning("API de debug deshabilitada: falta fastapi/uvicorn")
        return None
    return build_debug_api(
        account,
        fleet_status,
        metrics_today,
        settings.defense.mode.value,
        settings.log_file,
        settings.debug_api_port,
        threats,
    )


def _research_level(account: Account, key: str) -> int:
    """Account research level of `key`; 0 before the first refresh or when never researched."""
    research = account.research.get(key)
    return research.level if research is not None else 0


def _build_metrics(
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


def _load_universe(settings: Settings) -> UniverseParams:
    """Speeds of the universe (fetch with 10 s timeout, else cached); DataFileError if neither."""
    cache_file = PATHS_DIR / settings.universe.label / SERVER_DATA_CACHE_NAME
    return resolve_universe_params(settings.universe.host, cache_file, fetch_server_data)


async def _run(settings: Settings) -> None:
    task = asyncio.current_task()
    if task is not None:
        _cancel_on_stop_signals(task)
    universe = await asyncio.to_thread(_load_universe, settings)
    session = SessionManager(settings)
    try:
        await session.start()
        await session.ensure_session()
        bot, api = _build_bot(settings, session, universe)
        await _run_with_api(bot, api)
    finally:
        await session.close()


async def _run_with_api(bot: BotLoop, api: "DebugApi | None") -> None:
    """Run the bot; the debug API, if any, lives beside it and stops with it."""
    server = asyncio.create_task(api.serve()) if api is not None else None
    try:
        await bot.run()
    finally:
        if server is not None:
            server.cancel()
            await asyncio.gather(server, return_exceptions=True)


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
        DataFileError,
        NotAuthenticatedError,
        AccountNotFoundError,
        WrongUniverseError,
    ) as error:
        log.error("%s", error)
        return EXIT_FATAL
    return 0


if __name__ == "__main__":
    sys.exit(main())

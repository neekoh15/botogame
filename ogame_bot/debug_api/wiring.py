"""Builds the debug API for the bot: the publisher the loop calls and the coroutine that serves."""

import subprocess
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from importlib import metadata
from pathlib import Path

from ogame_bot.bot_loop import TickPublisher
from ogame_bot.debug_api.app import ApiInfo, create_app
from ogame_bot.debug_api.builder import FleetStatusSource, MetricsSource, SnapshotBuilder
from ogame_bot.debug_api.server import serve_api
from ogame_bot.debug_api.store import SnapshotPublisher, SnapshotStore
from ogame_bot.domain.account import Account

_GIT_TIMEOUT_SECONDS = 2.0


@dataclass(frozen=True)
class DebugApi:
    """`publisher` goes to the bot loop; `serve` runs until cancelled."""

    publisher: TickPublisher
    serve: Callable[[], Awaitable[None]]


def _version() -> str:
    """Short commit hash when the code runs from a checkout, else the package version."""
    try:
        out = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=Path(__file__).resolve().parent,
            capture_output=True,
            text=True,
            timeout=_GIT_TIMEOUT_SECONDS,
            check=True,
        )
        return out.stdout.strip() or "unknown"
    except (OSError, subprocess.SubprocessError):
        try:
            return metadata.version("ogame-bot")
        except metadata.PackageNotFoundError:
            return "unknown"


def build_debug_api(
    account: Account,
    fleet_status: FleetStatusSource,
    metrics_today: MetricsSource,
    defense_mode: str,
    log_file: Path,
    port: int,
) -> DebugApi:
    """Wire the store, the publisher and the app for `port`."""
    store = SnapshotStore()
    publisher = SnapshotPublisher(SnapshotBuilder(account, fleet_status, metrics_today), store)
    info = ApiInfo(time.time(), defense_mode, _version(), log_file)
    app = create_app(store, info, lambda: _today(metrics_today))

    async def serve() -> None:
        await serve_api(app, port)

    return DebugApi(publisher, serve)


def _today(source: MetricsSource) -> dict[str, object] | None:
    report = source()
    return dict(report) if report is not None else None

"""The read-only FastAPI app: every route is a GET that serves the last published snapshot."""

import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query

from ogame_bot.debug_api.builder import local_iso
from ogame_bot.debug_api.logs import MAX_LINES, tail_lines
from ogame_bot.debug_api.snapshot import HealthView, PlanView, StateView, TickData
from ogame_bot.debug_api.store import SnapshotStore

NO_TICKS = "sin ciclos todavia"
DEFAULT_LOG_LINES = 200


@dataclass(frozen=True)
class ApiInfo:
    """What the bot knows about itself that no tick changes."""

    started_at: float
    defense_mode: str
    version: str
    log_file: Path


def create_app(
    store: SnapshotStore,
    info: ApiInfo,
    metrics_today: Callable[[], dict[str, object] | None],
    clock: Callable[[], float] = time.time,
) -> FastAPI:
    """The app; `metrics_today` is read per request from the in-memory accumulator."""
    app = FastAPI(title="OGame bot debug API", description="Last tick only; read-only.")

    def data() -> TickData:
        snapshot = store.latest
        if snapshot is None or snapshot.data is None:
            raise HTTPException(status_code=503, detail=NO_TICKS)
        return snapshot.data

    @app.get("/health")
    def health() -> HealthView:
        snapshot = store.latest
        started = local_iso(info.started_at)
        if snapshot is None:
            return HealthView(
                last_tick_at=None,
                last_tick_age_s=None,
                tick_duration_s=None,
                outcome="none",
                error=None,
                session="in game",
                failed_recoveries=0,
                started_at=started,
                defense_mode=info.defense_mode,
                version=info.version,
                message=NO_TICKS,
            )
        return HealthView(
            last_tick_at=local_iso(snapshot.taken_at),
            last_tick_age_s=round(clock() - snapshot.taken_at, 1),
            tick_duration_s=round(snapshot.tick_duration_s, 2),
            outcome=snapshot.outcome,
            error=snapshot.error,
            session="recovering" if snapshot.failed_recoveries > 0 else "in game",
            failed_recoveries=snapshot.failed_recoveries,
            started_at=started,
            defense_mode=info.defense_mode,
            version=info.version,
            message="ok" if snapshot.error is None else "ultimo ciclo con error",
        )

    @app.get("/state")
    def state() -> StateView:
        return data().state

    @app.get("/plan")
    def plan() -> PlanView:
        return data().plan

    @app.get("/logs")
    def logs(n: int = Query(DEFAULT_LOG_LINES, ge=1, le=MAX_LINES)) -> dict[str, object]:
        return {"file": info.log_file.name, "lines": tail_lines(info.log_file, n)}

    @app.get("/metrics/today")
    def metrics_today_route() -> dict[str, object]:
        report = metrics_today()
        if report is None:
            raise HTTPException(status_code=503, detail=NO_TICKS)
        return report

    return app

"""Read-only probe of the fleet event list: prints what the bot would parse, saves the raw list.

Connects through the bot's normal session setup (CDP to the running Chrome), opens its OWN tab on
the overview and only issues GET reads (event list and event box). It never POSTs, sends, recalls
or checks a target, and never touches the bot's tab. The raw event list is saved sanitized (no
scripts, no token values) to logs/probe-events-<timestamp>.html.

Run from the repo root: uv run python -m scripts.probe_events
"""

import asyncio
import logging
import time
from pathlib import Path

from ogame_bot.chrome_launcher import cdp_is_listening
from ogame_bot.config import load_settings
from ogame_bot.game import endpoints
from ogame_bot.game.client import PageGameClient
from ogame_bot.game.contracts import Coords, EventSnapshot, FleetEvent
from ogame_bot.game.events import get_event_list_html, get_event_snapshot, sanitize_event_html
from ogame_bot.game.state import get_event_counts
from ogame_bot.session import SessionManager

LOG_DIR = Path("logs")


def _coords(c: Coords | None) -> str:
    if c is None:
        return "?"
    return f"{c.galaxy}:{c.system}:{c.position}({c.kind.name.lower()})"


def _describe(event: FleetEvent) -> str:
    mission = event.mission.name if event.mission else "UNKNOWN"
    return (
        f"  id={event.fleet_id} mission={mission} {_coords(event.origin)} -> "
        f"{_coords(event.target)} arrival={event.arrival} return={event.is_return} "
        f"hostile={event.hostile} ships={event.ship_count}"
    )


def _print_snapshot(snapshot: EventSnapshot) -> None:
    print(f"server_time={snapshot.server_time} events={len(snapshot.events)}")
    for event in snapshot.events:
        print(_describe(event))
    print(f"skipped rows: {snapshot.skipped}")


async def main() -> int:
    settings = load_settings()
    if not cdp_is_listening(settings.cdp_port):
        print("El Chrome del bot no esta abierto: inicia el bot primero (el probe no lo lanza).")
        return 1
    session = SessionManager(settings)
    await session.start()
    try:
        # Own tab: the bot's tab is never navigated. No ensure_session (it may log in / navigate).
        if not await session.is_in_game():
            print("Chrome no esta en el universo: abre el juego con el bot y reintenta.")
            return 1
        tab = await session.page.context.new_page()
        try:
            await tab.goto(
                f"{settings.universe.base_url}/game/index.php?page=ingame&component={endpoints.COMPONENT_OVERVIEW}"
            )
            client = PageGameClient(lambda: tab, asyncio.Lock(), settings.universe.base_url)
            await _probe(client)
        finally:
            await tab.close()
    finally:
        await session.close()
    return 0


async def _probe(client: PageGameClient) -> None:
    _print_snapshot(await get_event_snapshot(client))
    counts = await get_event_counts(client)
    print(
        f"event box: hostile={counts.hostile} neutral={counts.neutral} friendly={counts.friendly}"
    )
    html = sanitize_event_html(await get_event_list_html(client))
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    path = LOG_DIR / f"probe-events-{time.strftime('%Y%m%d-%H%M%S')}.html"
    path.write_text(html, encoding="utf-8")
    print(f"sanitized event list saved to {path}")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    raise SystemExit(asyncio.run(main()))

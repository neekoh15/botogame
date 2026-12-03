"""Live adapters of the detect-only defense: the event readers over the game client and the
dump file writer."""

import logging
from pathlib import Path

from ogame_bot.game.contracts import EventCounts, EventSnapshot
from ogame_bot.game.events import get_event_list_html, get_event_snapshot
from ogame_bot.game.protocols import GameClient
from ogame_bot.game.state import get_event_counts

log = logging.getLogger(__name__)

DUMP_FILE_NAME = "event_dump.html"


class LiveEventSource:
    """`WatchSource` over a `GameClient`; read-only."""

    def __init__(self, client: GameClient) -> None:
        self._client = client

    async def counts(self) -> EventCounts:
        return await get_event_counts(self._client)

    async def snapshot(self) -> EventSnapshot:
        return await get_event_snapshot(self._client)

    async def event_html(self) -> str:
        return await get_event_list_html(self._client)


class DumpFile:
    """Saves the latest sanitized event list in `directory`, replacing the previous one."""

    def __init__(self, directory: Path) -> None:
        self._path = directory / DUMP_FILE_NAME

    def __call__(self, html: str) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._path.write_text(html, encoding="utf-8")
        log.info("Volcado de eventos guardado en %s", self._path)

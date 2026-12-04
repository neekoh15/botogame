"""One-shot, read-only capture of the real fleet-movement markup, for building the parser.

When own fleets are in flight and the capture files are missing, reads the movement page and the
event list once, strips tokens and session ids, and saves them under `logs/captures/`. After both
files exist it does nothing. Any failure is one warning and a retry a few minutes later.
"""

import logging
import re
import time
from collections.abc import Callable, Mapping
from pathlib import Path

from ogame_bot.domain.expeditions import ExpeditionPolicy, FleetPort
from ogame_bot.game.contracts import (
    ActionResult,
    Coords,
    FleetStatus,
    GameClient,
    GameError,
    TechId,
)
from ogame_bot.game.events import REDACTED, get_event_list_html, sanitize_event_html

logger = logging.getLogger(__name__)

CAPTURE_DIR = Path("logs/captures")
MOVEMENT_FILE = "movement.html"
EVENTLIST_FILE = "eventlist.html"
COMPONENT_MOVEMENT = "movement"
RETRY_SECONDS = 600.0

_SESSION_RE = re.compile(
    r"""((?:PHPSESSID|sessionid|session_id|sid|gf-token\w*)["']?\s*[:=]\s*["']?)[A-Za-z0-9_\-.%]{8,}""",
    re.IGNORECASE,
)
_TOKEN_FIELD_RE = re.compile(r"""(name=["']\w*token\w*["'][^>]*?value=["'])[^"']*""", re.IGNORECASE)


def sanitize_capture(html: str) -> str:
    """`html` without scripts, token values, hidden token inputs or session ids."""
    html = sanitize_event_html(html)
    html = _TOKEN_FIELD_RE.sub(rf"\1{REDACTED}", html)
    return _SESSION_RE.sub(rf"\1{REDACTED}", html)


class MovementCapture:
    """Writes the two capture files once; `maybe_capture` is safe to call every tick."""

    def __init__(
        self,
        client: GameClient,
        directory: Path = CAPTURE_DIR,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._client = client
        self._dir = directory
        self._clock = clock
        self._done = False
        self._next_try = 0.0

    async def maybe_capture(self, status: FleetStatus) -> None:
        """Capture when fleets are in flight and the files are missing; never raises."""
        if self._done or status.fleets_used <= 0 or self._clock() < self._next_try:
            return
        if self._files_exist():
            self._done = True
            return
        try:
            movement = await self._client.get_html(COMPONENT_MOVEMENT)
            eventlist = await get_event_list_html(self._client)
            self._write(movement, eventlist)
        except (GameError, OSError) as exc:
            self._next_try = self._clock() + RETRY_SECONDS
            logger.warning("Captura de movimiento de flotas fallida: %s", type(exc).__name__)
            return
        self._done = True
        logger.info("Captura de movimiento de flotas guardada en logs/captures/")

    def _files_exist(self) -> bool:
        return (self._dir / MOVEMENT_FILE).exists() and (self._dir / EVENTLIST_FILE).exists()

    def _write(self, movement: str, eventlist: str) -> None:
        self._dir.mkdir(parents=True, exist_ok=True)
        (self._dir / MOVEMENT_FILE).write_text(sanitize_capture(movement), encoding="utf-8")
        (self._dir / EVENTLIST_FILE).write_text(sanitize_capture(eventlist), encoding="utf-8")


class CapturingFleetPort:
    """A `FleetPort` that delegates to `inner` and offers each fleet status to the capture."""

    def __init__(self, inner: FleetPort, capture: MovementCapture) -> None:
        self._inner = inner
        self._capture = capture

    async def fleet_status(self) -> FleetStatus:
        status = await self._inner.fleet_status()
        await self._capture.maybe_capture(status)
        return status

    async def send_expedition(
        self, ships: Mapping[TechId, int], target_coords: Coords, policy: ExpeditionPolicy
    ) -> ActionResult:
        return await self._inner.send_expedition(ships, target_coords, policy)

"""Read-only fleet event list: the snapshot the defense reads, and a sanitizer for debug dumps.

`get_event_snapshot` GETs `endpoints.CATCH_EVENTS`: `serverTime` (epoch s) and `content.eventlist`
(HTML). The row markup follows the game's own event list, still UNVERIFIED against a live list
with fleets (`scripts/probe_events.py` prints what was parsed so it can be checked).
Every time is server-relative; the local clock is never used.
"""

import logging
import re
from typing import Any

from ogame_bot.game import endpoints
from ogame_bot.game._dom import Node, parse_html
from ogame_bot.game.contracts import (
    Coords,
    CoordsKind,
    EventSnapshot,
    FleetEvent,
    GameClient,
    GameError,
    Mission,
)

logger = logging.getLogger(__name__)

_COORDS_RE = re.compile(r"(\d+):(\d+):(\d+)")
_TRAILING_NUMBER_RE = re.compile(r"(\d+)$")
_ROW_CLASS = "eventFleet"
_HOSTILE_CLASS = "hostile"
_ACS_CLASS = "allianceAttack"
_ORIGIN_COORDS = "coordsOrigin"
_ORIGIN_ICON = "originFleet"
_TARGET_COORDS = "destCoords"
_TARGET_ICON = "destFleet"
_SHIPS_CELL = "detailsFleet"
_KIND_BY_CLASS = {"moon": CoordsKind.MOON, "tf": CoordsKind.DEBRIS, "debris": CoordsKind.DEBRIS}

_SCRIPT_RE = re.compile(r"<script\b.*?</script\s*>", re.IGNORECASE | re.DOTALL)
_TOKEN_INPUT_RE = re.compile(r"<input\b[^>]*token[^>]*>", re.IGNORECASE)
_VALUE_ATTR_RE = re.compile(r"""(value\s*=\s*)(["']).*?\2""", re.IGNORECASE | re.DOTALL)
_TOKEN_PAIR_RE = re.compile(r"""(token["']?\s*[:=]\s*["']?)[A-Za-z0-9_\-]{8,}""", re.IGNORECASE)
REDACTED = "<redacted>"


# --- sanitizer


def sanitize_event_html(html: str) -> str:
    """`html` without `<script>` blocks and without token values, safe to save for debugging."""
    html = _SCRIPT_RE.sub("", html)
    html = _TOKEN_INPUT_RE.sub(lambda m: _VALUE_ATTR_RE.sub(rf"\1\2{REDACTED}\2", m.group(0)), html)
    return _TOKEN_PAIR_RE.sub(rf"\1{REDACTED}", html)


# --- pure parsers


def parse_event_snapshot(html: str, server_time: int) -> EventSnapshot:
    """Fleet movements of the event list HTML; rows that cannot be read count in `skipped`.

    A row is `tr.eventFleet` with `id` (ends in the fleet id), `data-mission-type`,
    `data-return-flight` and `data-arrival-time`. Origin and target are the coordinates in
    `.coordsOrigin` / `.destCoords`, their type (planet, moon, debris) comes from the icon in
    `.originFleet` / `.destFleet`. A `hostile` class anywhere in the row marks a hostile fleet and
    an `allianceAttack` class marks a union attack. Rows without a readable id, arrival time or
    mission number are skipped and counted.
    """
    rows = parse_html(html).find_all("tr", _ROW_CLASS)
    events = [_parse_row(row) for row in rows]
    return EventSnapshot(
        server_time=server_time,
        events=tuple(e for e in events if e is not None),
        skipped=events.count(None),
    )


def _parse_row(row: Node) -> FleetEvent | None:
    id_match = _TRAILING_NUMBER_RE.search(row.attrs.get("id") or "")
    arrival = row.int_attr("data-arrival-time")
    mission_number = row.int_attr("data-mission-type")
    if id_match is None or arrival is None or mission_number is None:
        return None
    classes = set().union(*(n.classes for n in row.walk()))
    return FleetEvent(
        fleet_id=int(id_match.group(1)),
        mission=Mission.UNION_ATTACK if _ACS_CLASS in classes else _mission_or_none(mission_number),
        origin=_coords(row, _ORIGIN_COORDS, _ORIGIN_ICON),
        target=_coords(row, _TARGET_COORDS, _TARGET_ICON),
        arrival=arrival,
        is_return=row.attrs.get("data-return-flight") == "true",
        hostile=_HOSTILE_CLASS in classes,
        ship_count=_ship_count(row),
    )


def _mission_or_none(number: int) -> Mission | None:
    try:
        return Mission(number)
    except ValueError:
        return None


def _coords(row: Node, coords_class: str, icon_class: str) -> Coords | None:
    cell = next((n for n in row.walk() if coords_class in n.classes), None)
    match = _COORDS_RE.search(cell.all_text()) if cell is not None else None
    if match is None:
        return None
    try:
        return Coords(*(int(g) for g in match.groups()), kind=_kind(row, icon_class))
    except ValueError:
        return None


def _kind(row: Node, icon_class: str) -> CoordsKind:
    for cell in (n for n in row.walk() if icon_class in n.classes):
        for node in cell.walk():
            for css_class, kind in _KIND_BY_CLASS.items():
                if css_class in node.classes:
                    return kind
    return CoordsKind.PLANET


def _ship_count(row: Node) -> int | None:
    cell = next((n for n in row.walk() if _SHIPS_CELL in n.classes), None)
    digits = re.sub(r"\D", "", cell.all_text()) if cell is not None else ""
    return int(digits) if digits else None


# --- readers


async def get_event_snapshot(client: GameClient) -> EventSnapshot:
    """The event list with the server time, from `endpoints.CATCH_EVENTS`.

    Raises `GameError` when the reply has no `serverTime` or no `content.eventlist`: without them
    arrival times cannot be read safely and the local clock is never a substitute. Logs one
    warning when some rows were skipped.
    """
    ep = endpoints.CATCH_EVENTS
    data = await client.get_json(ep.page, ep.component, ep.action, ep.query())
    snapshot = parse_event_snapshot(_eventlist_html(data), _server_time(data))
    if snapshot.skipped:
        logger.warning("event list: %d unreadable fleet row(s) skipped", snapshot.skipped)
    return snapshot


async def get_event_list_html(client: GameClient) -> str:
    """Raw `content.eventlist` HTML (for the debug dump of `sanitize_event_html`)."""
    ep = endpoints.CATCH_EVENTS
    return _eventlist_html(await client.get_json(ep.page, ep.component, ep.action, ep.query()))


def _eventlist_html(data: dict[str, Any]) -> str:
    content = data.get("content")
    html = content.get("eventlist") if isinstance(content, dict) else None
    if not isinstance(html, str):
        ep = endpoints.CATCH_EVENTS
        raise GameError(f"unexpected {ep.component}/{ep.action} response: no content.eventlist")
    return html


def _server_time(data: dict[str, Any]) -> int:
    value = data.get("serverTime")
    if isinstance(value, bool) or not isinstance(value, (int, str)):
        raise GameError("event list response has no serverTime")
    try:
        return int(value)
    except ValueError:
        raise GameError("event list response has an unreadable serverTime") from None

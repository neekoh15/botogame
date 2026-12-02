"""Production queues of a planet, read from the overview page boxes.

`parse_queues` is pure; `get_queues` fetches the overview through the injected `GameClient`.
"""

import re

from ogame_bot.game import endpoints
from ogame_bot.game._dom import Node, parse_html
from ogame_bot.game.contracts import GameClient, GameError, QueueEntry, Queues

_BUILDING_BOX = "productionboxbuildingcomponent"
_RESEARCH_BOX = "productionboxresearchcomponent"
_SHIPYARD_BOX = "productionboxshipyardcomponent"
_CANCEL_TEMPLATE = r"cancel{kind}\(\s*(\d+)\s*,\s*(\d+)"
_CANCEL_LEVEL_RE = re.compile(r"level\s+(\d+)", re.IGNORECASE)
_NUMBER_RE = re.compile(r"(\d+)")
_OPEN_TECH_RE = re.compile(r"openTech=(\d+)")
_DURATION_RE = re.compile(r"^P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?$")
_SECONDS_PER_UNIT = (86400, 3600, 60, 1)


def parse_duration_seconds(duration: str) -> int:
    """Seconds of an ISO-8601 duration such as `PT1H2M3S` (days allowed); `GameError` otherwise."""
    text = duration.strip()
    match = _DURATION_RE.match(text)
    if match is None or not any(match.groups()):
        raise GameError(f"unreadable countdown duration {duration!r}")
    return sum(
        int(g or 0) * unit for g, unit in zip(match.groups(), _SECONDS_PER_UNIT, strict=True)
    )


def parse_queues(html: str) -> Queues:
    """The building, research and shipyard queues of the overview HTML (None = idle box).

    Raises `GameError` when a box is missing or neither idle nor readable.
    """
    root = parse_html(html)
    return Queues(
        building=_cancel_entry(_box(root, _BUILDING_BOX), "building", "buildingCountdown"),
        research=_cancel_entry(_box(root, _RESEARCH_BOX), "research", "researchCountdown"),
        shipyard=_shipyard_entry(_box(root, _SHIPYARD_BOX)),
    )


def _box(root: Node, box_id: str) -> Node:
    box = root.find_by_id(box_id)
    if box is None:
        raise GameError(f"overview has no #{box_id}")
    return box


def _is_idle(box: Node) -> bool:
    return any("idle" in td.classes for td in box.find_all("td"))


def _seconds_left(box: Node, css_class: str) -> int:
    for time in box.find_all("time", css_class):
        return parse_duration_seconds(time.attrs.get("datetime") or "")
    raise GameError(f"queue box without a .{css_class} countdown")


def _cancel_entry(box: Node, kind: str, countdown_class: str) -> QueueEntry | None:
    """Building or research box: tech and list id from the `cancel<kind>(...)` link."""
    if _is_idle(box):
        return None
    pattern = re.compile(_CANCEL_TEMPLATE.format(kind=kind))
    for link in box.find_all("a"):
        onclick = link.attrs.get("onclick") or ""
        match = pattern.search(onclick)
        if match:
            level = _target_level(box, onclick)
            seconds = _seconds_left(box, countdown_class)
            return QueueEntry(int(match.group(1)), level, int(match.group(2)), seconds)
    raise GameError(f"{kind} queue box without a cancel{kind} link")


def _target_level(box: Node, cancel_text: str) -> int:
    """Target level from the cancel text ("...level 2 on planet..."), else the `.level` span."""
    match = _CANCEL_LEVEL_RE.search(cancel_text)
    if match:
        return int(match.group(1))
    for span in box.find_all("span", "level"):
        match = _NUMBER_RE.search(span.all_text())
        if match:
            return int(match.group(1))
    raise GameError("queue box without a target level")


def _shipyard_entry(box: Node) -> QueueEntry | None:
    """Shipyard box: tech from `openTech=<id>`, amount from `.shipSumCount`, TOTAL countdown."""
    if _is_idle(box):
        return None
    tech_id = _open_tech(box)
    amount = _ship_amount(box)
    if tech_id is None or amount is None:
        raise GameError("shipyard queue box without a tech or an amount")
    return QueueEntry(tech_id, amount, None, _seconds_left(box, "shipyardCountdown"))


def _open_tech(box: Node) -> int | None:
    for link in box.find_all("a"):
        match = _OPEN_TECH_RE.search(link.attrs.get("href") or "")
        if match:
            return int(match.group(1))
    return None


def _ship_amount(box: Node) -> int | None:
    for node in box.find_all("div", "shipSumCount"):
        match = _NUMBER_RE.search(node.all_text())
        if match:
            return int(match.group(1))
    return None


async def get_queues(client: GameClient, *, planet_id: int | None = None) -> Queues:
    """What each queue of the planet is building, from the overview page."""
    html = await client.get_html(endpoints.COMPONENT_OVERVIEW, planet_id=planet_id)
    return parse_queues(html)

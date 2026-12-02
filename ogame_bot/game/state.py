"""Read-only game state: resources, technology lists, technology details, event counts.

No function here changes game state. All take an injected `GameClient` (and `Catalog` where
technologies are resolved) and an optional `planet_id` (None = the selected planet).
"""

import logging
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from html.parser import HTMLParser
from typing import Any

from ogame_bot.game import endpoints
from ogame_bot.game.contracts import (
    Catalog,
    Coords,
    Cost,
    EventCounts,
    FleetEvent,
    GameClient,
    GameError,
    Mission,
    Resources,
    Tech,
    TechCategory,
    TechDetails,
    TechState,
    TechStatus,
)

logger = logging.getLogger(__name__)

_STATUS_BY_MARKUP = {
    "on": TechStatus.AVAILABLE,
    "disabled": TechStatus.INSUFFICIENT_RESOURCES,
    "off": TechStatus.REQUIREMENTS_NOT_MET,
}
_VOID_TAGS = frozenset({"br", "img", "input", "hr", "meta", "link", "area", "base", "col", "wbr"})
_COORDS_RE = re.compile(r"(\d+):(\d+):(\d+)")
_TRAILING_NUMBER_RE = re.compile(r"(\d+)$")
_COST_RESOURCES = ("metal", "crystal", "deuterium", "energy")


# --- minimal DOM, enough for the game's server-rendered fragments


@dataclass
class _Node:
    tag: str
    attrs: dict[str, str | None] = field(default_factory=dict)
    children: list["_Node"] = field(default_factory=list)
    text: str = ""

    @property
    def classes(self) -> set[str]:
        return set((self.attrs.get("class") or "").split())

    def walk(self) -> Iterator["_Node"]:
        yield self
        for child in self.children:
            yield from child.walk()

    def find_all(self, tag: str, css_class: str | None = None) -> list["_Node"]:
        return [
            n for n in self.walk() if n.tag == tag and (css_class is None or css_class in n.classes)
        ]

    def all_text(self) -> str:
        return "".join(n.text for n in self.walk()).strip()

    def int_attr(self, name: str) -> int | None:
        try:
            return int(self.attrs.get(name) or "")
        except ValueError:
            return None


class _TreeBuilder(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = _Node("root")
        self._stack = [self.root]

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        node = _Node(tag, dict(attrs))
        self._stack[-1].children.append(node)
        if tag not in _VOID_TAGS:
            self._stack.append(node)

    def handle_endtag(self, tag: str) -> None:
        for i in range(len(self._stack) - 1, 0, -1):
            if self._stack[i].tag == tag:
                del self._stack[i:]
                return

    def handle_data(self, data: str) -> None:
        self._stack[-1].text += data


def _parse_html(html: str) -> _Node:
    builder = _TreeBuilder()
    builder.feed(html)
    builder.close()
    return builder.root


# --- pure parsers


def parse_resources(data: dict[str, Any]) -> Resources:
    """`Resources` from a fetchResources response (`resources.<name>.amount`)."""
    block = data.get("resources", {})

    def amount(name: str) -> int | None:
        entry = block.get(name)
        return None if entry is None else int(entry.get("amount", 0))

    return Resources(
        metal=amount("metal") or 0,
        crystal=amount("crystal") or 0,
        deuterium=amount("deuterium") or 0,
        energy=amount("energy") or 0,
        food=amount("food"),
        population=amount("population"),
    )


def parse_tech_list(html: str) -> dict[int, tuple[int, TechStatus]]:
    """`{tech id: (level or amount, status)}` for every `li.technology` of a list page.

    Entries with an unknown status or without a numeric id are skipped.
    """
    parsed: dict[int, tuple[int, TechStatus]] = {}
    for li in _parse_html(html).find_all("li", "technology"):
        tech_id = li.int_attr("data-technology")
        status = _STATUS_BY_MARKUP.get(li.attrs.get("data-status") or "")
        if tech_id is not None and status is not None:
            parsed[tech_id] = (_list_value(li), status)
    return parsed


def _list_value(li: _Node) -> int:
    for node in li.walk():
        if node.tag == "span" and node.classes & {"level", "amount"}:
            return node.int_attr("data-value") or 0
    return 0


def parse_tech_details(html: str) -> tuple[Cost, int]:
    """Cost per unit and `max_buildable` from the technologydetails HTML."""
    root = _parse_html(html)
    amounts = dict.fromkeys(_COST_RESOURCES, 0)
    for costs in root.find_all("div", "costs"):
        for li in costs.find_all("li", "resource"):
            for name in _COST_RESOURCES:
                if name in li.classes:
                    amounts[name] = li.int_attr("data-value") or 0
    return Cost(**amounts), _max_buildable(root)


def _max_buildable(root: _Node) -> int:
    for node in root.find_all("input"):
        if node.attrs.get("id") == "build_amount":
            return 0 if "disabled" in node.attrs else node.int_attr("max") or 0
    return 0


def parse_fleet_events(html: str) -> list[FleetEvent]:
    """Fleet movements of the event list HTML. UNVERIFIED against a live non-empty list.

    Rows are `tr.eventFleet` carrying `id` (ends in the fleet id), `data-mission-type`,
    `data-return-flight` and `data-arrival-time`; origin/target are the coordinates in
    `.coordsOrigin` / `.destCoords`; a `hostile` class anywhere in the row marks a hostile fleet.
    Rows whose id, mission number or arrival time cannot be read are skipped.
    """
    events = [_parse_event_row(row) for row in _parse_html(html).find_all("tr", "eventFleet")]
    return [event for event in events if event is not None]


def _parse_event_row(row: _Node) -> FleetEvent | None:
    id_match = _TRAILING_NUMBER_RE.search(row.attrs.get("id") or "")
    arrival = row.int_attr("data-arrival-time")
    mission_number = row.int_attr("data-mission-type")
    if id_match is None or arrival is None or mission_number is None:
        return None
    return FleetEvent(
        fleet_id=int(id_match.group(1)),
        mission=_mission_or_none(mission_number),
        origin=_coords_in(row, "coordsOrigin"),
        target=_coords_in(row, "destCoords"),
        arrival=arrival,
        is_return=row.attrs.get("data-return-flight") == "true",
        hostile=any("hostile" in n.classes for n in row.walk()),
    )


def _mission_or_none(number: int) -> Mission | None:
    try:
        return Mission(number)
    except ValueError:
        return None


def _coords_in(row: _Node, css_class: str) -> Coords | None:
    for cell in row.walk():
        match = _COORDS_RE.search(cell.all_text()) if css_class in cell.classes else None
        if match:
            try:
                return Coords(*(int(g) for g in match.groups()))
            except ValueError:
                return None
    return None


# --- readers


async def get_resources(client: GameClient, *, planet_id: int | None = None) -> Resources:
    """Current resources of the planet via `endpoints.FETCH_RESOURCES`.

    Maps `resources.<name>.amount` to `Resources` (energy from the `energy` entry; food and
    population stay None when the game omits them).
    """
    ep = endpoints.FETCH_RESOURCES
    data = await client.get_json(ep.page, ep.component, ep.action, ep.query(), planet_id=planet_id)
    return parse_resources(data)


async def get_tech_states(
    client: GameClient,
    catalog: Catalog,
    category: TechCategory,
    *,
    planet_id: int | None = None,
) -> list[TechState]:
    """Level or amount and status of every tech of `category`.

    Fetches each page in `endpoints.CATEGORY_COMPONENTS[category]` with `get_html` and parses
    `li.technology[data-technology][data-status]` with its `.level` / `.amount` `data-value`.
    Status mapping: on -> AVAILABLE, disabled -> INSUFFICIENT_RESOURCES, off ->
    REQUIREMENTS_NOT_MET. Techs the page lists but the catalog lacks are skipped; only techs of
    `category` are returned.
    """
    listed: dict[int, tuple[int, TechStatus]] = {}
    for component in endpoints.CATEGORY_COMPONENTS[category]:
        listed.update(parse_tech_list(await client.get_html(component, planet_id=planet_id)))
    return [
        TechState(tech, *listed[tech.id])
        for tech in catalog.by_category(category)
        if tech.id in listed
    ]


async def get_tech_details(
    client: GameClient, tech: Tech, *, planet_id: int | None = None
) -> TechDetails:
    """Cost per unit/level and `max_buildable` from `endpoints.TECH_DETAILS` (`technology=<id>`).

    Parses `.costs li.resource[data-value]` (metal, crystal, deuterium, energy) and
    `input#build_amount[max]` (0 when the input is absent, e.g. requirements not met).
    """
    ep = endpoints.TECH_DETAILS
    query = ep.query(**{endpoints.FIELD_TECHNOLOGY: tech.id})
    data = await client.get_json(ep.page, ep.component, ep.action, query, planet_id=planet_id)
    html = _content_html(data, "technologydetails")
    if html is None:
        raise GameError(
            f"unexpected {ep.component}/{ep.action} response: no content.technologydetails"
        )
    cost, max_buildable = parse_tech_details(html)
    return TechDetails(tech, cost, max_buildable)


async def get_event_counts(client: GameClient) -> EventCounts:
    """Hostile, neutral and friendly fleet counts from `endpoints.FETCH_EVENT_BOX`."""
    ep = endpoints.FETCH_EVENT_BOX
    data = await client.get_json(ep.page, ep.component, ep.action, ep.query())
    return EventCounts(
        hostile=int(data.get("hostile", 0)),
        neutral=int(data.get("neutral", 0)),
        friendly=int(data.get("friendly", 0)),
    )


async def get_fleet_events(client: GameClient) -> list[FleetEvent]:
    """Fleet movements from `endpoints.CATCH_EVENTS` (`content.eventlist` HTML), own and foreign.

    Rows with an unparseable fleet id are skipped. Source of the ids `fleet.recall_fleet` takes.
    """
    ep = endpoints.CATCH_EVENTS
    data = await client.get_json(ep.page, ep.component, ep.action, ep.query())
    html = _content_html(data, "eventlist")
    if html is None:
        logger.warning("unexpected %s/%s response: no content.eventlist", ep.component, ep.action)
        return []
    return parse_fleet_events(html)


def _content_html(data: dict[str, Any], key: str) -> str | None:
    content = data.get("content")
    html = content.get(key) if isinstance(content, dict) else None
    return html if isinstance(html, str) else None

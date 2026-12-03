"""Read-only game state: resources, technology lists, technology details, event counts.

No function here changes game state. All take an injected `GameClient` (and `Catalog` where
technologies are resolved) and an optional `planet_id` (None = the selected planet).
"""

import logging
from typing import Any

from ogame_bot.game import endpoints
from ogame_bot.game._dom import Node, parse_html
from ogame_bot.game.contracts import (
    Catalog,
    Cost,
    EventCounts,
    GameClient,
    GameError,
    Resources,
    Tech,
    TechCategory,
    TechDetails,
    TechState,
    TechStatus,
)
from ogame_bot.game.models import PerResource

logger = logging.getLogger(__name__)

_STATUS_BY_MARKUP = {
    "on": TechStatus.AVAILABLE,
    "disabled": TechStatus.INSUFFICIENT_RESOURCES,
    "off": TechStatus.REQUIREMENTS_NOT_MET,
    "active": TechStatus.IN_PROGRESS,
}
_COST_RESOURCES = ("metal", "crystal", "deuterium", "energy")


# --- pure parsers


def parse_resources(data: dict[str, Any]) -> Resources:
    """`Resources` from a fetchResources response (`resources.<name>.amount`).

    `storage` and `production` are filled only when all three resources report them.
    """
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
        storage=_per_resource(block, "storage"),
        production=_per_resource(block, "production"),
    )


def _per_resource(block: dict[str, Any], field: str) -> PerResource | None:
    """One `field` number per tradable resource, or None if any of them lacks it."""
    values: list[float] = []
    for name in ("metal", "crystal", "deuterium"):
        entry = block.get(name)
        value = entry.get(field) if isinstance(entry, dict) else None
        if not isinstance(value, int | float) or isinstance(value, bool):
            return None
        values.append(float(value))
    return PerResource(*values)


def parse_tech_list(html: str) -> dict[int, tuple[int, TechStatus]]:
    """`{tech id: (level or amount, status)}` for every `li.technology` of a list page.

    Entries without a numeric id are skipped; an unknown `data-status` raises `GameError`, so a
    new game status is never silently dropped. An `active` entry keeps its CURRENT level.
    """
    parsed: dict[int, tuple[int, TechStatus]] = {}
    for li in parse_html(html).find_all("li", "technology"):
        tech_id = li.int_attr("data-technology")
        if tech_id is None:
            continue
        markup = li.attrs.get("data-status") or ""
        if markup not in _STATUS_BY_MARKUP:
            raise GameError(f"unknown data-status {markup!r} on technology {tech_id}")
        parsed[tech_id] = (_list_value(li), _STATUS_BY_MARKUP[markup])
    return parsed


def _list_value(li: Node) -> int:
    for node in li.walk():
        if node.tag == "span" and node.classes & {"level", "amount"}:
            return node.int_attr("data-value") or 0
    return 0


def parse_tech_details(html: str) -> tuple[Cost, int]:
    """Cost per unit and `max_buildable` from the technologydetails HTML."""
    root = parse_html(html)
    amounts = dict.fromkeys(_COST_RESOURCES, 0)
    for costs in root.find_all("div", "costs"):
        for li in costs.find_all("li", "resource"):
            for name in _COST_RESOURCES:
                if name in li.classes:
                    amounts[name] = li.int_attr("data-value") or 0
    return Cost(**amounts), _max_buildable(root)


def _max_buildable(root: Node) -> int:
    for node in root.find_all("input"):
        if node.attrs.get("id") == "build_amount":
            return 0 if "disabled" in node.attrs else node.int_attr("max") or 0
    return 0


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
    REQUIREMENTS_NOT_MET, active -> IN_PROGRESS (current level). Techs the page lists but the
    catalog lacks are skipped; only techs of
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


def _content_html(data: dict[str, Any], key: str) -> str | None:
    content = data.get("content")
    html = content.get(key) if isinstance(content, dict) else None
    return html if isinstance(html, str) else None

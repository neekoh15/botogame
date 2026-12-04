"""Read-only list of the own fleets in flight, with the ships of each, from the movement page.

`get_fleet_movements` GETs `component=movement`: one `div.fleetDetails` per fleet (an outbound
leg and its return are one fleet), with `data-mission-type`, `data-return-flight` and a
`table.fleetinfo` tooltip listing the ships by their localized name, then the shipment. Names
resolve through the catalog. A fleet whose ships cannot be read fails the whole read: a partial
list would undercount the fleet.
"""

import re
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass

from ogame_bot.game import endpoints
from ogame_bot.game._dom import Node, parse_html
from ogame_bot.game.contracts import Catalog, Coords, CoordsKind, GameClient, GameError, Mission
from ogame_bot.game.errors import UnknownTechError

_FLEET_CLASS = "fleetDetails"
_FLEET_ID_RE = re.compile(r"(\d+)$")
_COORDS_RE = re.compile(r"(\d+):(\d+):(\d+)")
_SHIPMENT_HEADER = "shipment"
_NOT_RETURN = frozenset({"", "0", "false"})
_KIND_BY_CLASS = {"moon": CoordsKind.MOON, "tf": CoordsKind.DEBRIS, "debris": CoordsKind.DEBRIS}


@dataclass(frozen=True)
class FleetMovement:
    """One own fleet in flight: `ships` maps the catalog key to the count it carries."""

    fleet_id: int
    mission: Mission | None
    origin: Coords | None
    target: Coords | None
    is_return: bool
    ships: Mapping[str, int]


def parse_fleet_movements(html: str, catalog: Catalog) -> tuple[FleetMovement, ...]:
    """The fleets of the movement page; `GameError` when one has no id or unreadable ships."""
    root = parse_html(html)
    return tuple(_parse_fleet(n, catalog) for n in root.find_all("div", _FLEET_CLASS))


def _parse_fleet(row: Node, catalog: Catalog) -> FleetMovement:
    id_match = _FLEET_ID_RE.search(row.attrs.get("id") or "")
    if id_match is None:
        raise GameError("movement fleet without an id")
    mission = row.int_attr("data-mission-type")
    return FleetMovement(
        fleet_id=int(id_match.group(1)),
        mission=_mission(mission),
        origin=_coords(row, "originCoords", "originPlanet"),
        target=_coords(row, "destinationCoords", "destinationPlanet"),
        is_return=(row.attrs.get("data-return-flight") or "").lower() not in _NOT_RETURN,
        ships=_ships(row, catalog),
    )


def _mission(number: int | None) -> Mission | None:
    try:
        return Mission(number) if number is not None else None
    except ValueError:
        return None


def _coords(row: Node, coords_class: str, planet_class: str) -> Coords | None:
    cell = next((n for n in row.walk() if coords_class in n.classes), None)
    match = _COORDS_RE.search(cell.all_text()) if cell is not None else None
    if match is None:
        return None
    kind = CoordsKind.PLANET
    for node in (n for c in row.walk() if planet_class in c.classes for n in c.walk()):
        kind = next((k for css, k in _KIND_BY_CLASS.items() if css in node.classes), kind)
    try:
        return Coords(*(int(g) for g in match.groups()), kind=kind)
    except ValueError:
        return None


def _ships(row: Node, catalog: Catalog) -> dict[str, int]:
    table = next((n for n in row.walk() if n.tag == "table" and "fleetinfo" in n.classes), None)
    if table is None:
        raise GameError("movement fleet without a ships tooltip")
    ships: Counter[str] = Counter()
    for tr in table.find_all("tr"):
        if tr.find_all("th") and tr.all_text().lower().startswith(_SHIPMENT_HEADER):
            break
        cells = [n for n in tr.children if n.tag == "td"]
        count = _count(cells[1].all_text()) if len(cells) == 2 else None
        if count is not None:
            ships[_ship_key(cells[0].all_text(), catalog)] += count
    return dict(ships)


def _ship_key(label: str, catalog: Catalog) -> str:
    try:
        return catalog.resolve(label.strip().rstrip(":").strip()).key
    except UnknownTechError as exc:
        raise GameError(f"movement ship not in the catalog: {label.strip()!r}") from exc


def _count(text: str) -> int | None:
    digits = re.sub(r"\D", "", text)
    return int(digits) if digits else None


async def get_fleet_movements(client: GameClient, catalog: Catalog) -> tuple[FleetMovement, ...]:
    """The own fleets in flight (GET only); `GameError` when the page cannot be read."""
    return parse_fleet_movements(await client.get_html(endpoints.COMPONENT_MOVEMENT), catalog)

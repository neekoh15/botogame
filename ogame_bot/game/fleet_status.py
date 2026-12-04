"""Fleet and expedition slots and docked ships, read from the fleetdispatch page JS vars.

`parse_fleet_status` is pure; `get_fleet_status` fetches the page through the injected client.
"""

import json
import re

from ogame_bot.game import endpoints
from ogame_bot.game.contracts import FleetStatus, GameClient, GameError
from ogame_bot.game.page_vars import js_int_var

_SHIPS_RE = re.compile(r"\bvar\s+shipsOnPlanet\s*=\s*(\[.*?\])\s*;", re.DOTALL)


def _ships(html: str) -> dict[int, int]:
    match = _SHIPS_RE.search(html)
    if match is None:
        raise GameError("fleetdispatch page without the JS var shipsOnPlanet")
    try:
        entries = json.loads(match.group(1))
        counts = {int(e["id"]): int(e["number"]) for e in entries}
    except (ValueError, KeyError, TypeError) as exc:
        raise GameError(f"unreadable shipsOnPlanet: {exc}") from exc
    return {ship: number for ship, number in counts.items() if number > 0}


def parse_fleet_status(html: str) -> FleetStatus:
    """`FleetStatus` from the fleetdispatch HTML; `GameError` when a var is missing."""
    return FleetStatus(
        fleets_used=js_int_var(html, "fleetCount"),
        fleets_max=js_int_var(html, "maxFleetCount"),
        expeditions_used=js_int_var(html, "expeditionCount"),
        expeditions_max=js_int_var(html, "maxExpeditionCount"),
        ships=_ships(html),
    )


async def get_fleet_status(client: GameClient, *, planet_id: int | None = None) -> FleetStatus:
    """Slots in use and available, and the ships docked on the planet."""
    html = await client.get_html(endpoints.COMPONENT_FLEETDISPATCH, planet_id=planet_id)
    return parse_fleet_status(html)

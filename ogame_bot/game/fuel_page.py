"""`FleetDispatchData` from the fleetdispatch page JS vars, plus the fetch through the client."""

from ogame_bot.game import endpoints
from ogame_bot.game.contracts import Coords, CoordsKind, GameClient, GameError
from ogame_bot.game.fuel import FleetDispatchData, FuelRules, ShipFuelData
from ogame_bot.game.page_vars import js_int_var, js_json_var


def _rules(html: str) -> FuelRules:
    return FuelRules(
        max_galaxy=js_int_var(html, "MAX_GALAXY"),
        max_system=js_int_var(html, "MAX_SYSTEM"),
        donut_galaxy=js_int_var(html, "DONUT_GALAXY") == 1,
        donut_system=js_int_var(html, "DONUT_SYSTEM") == 1,
        speed_peaceful=js_int_var(html, "SPEEDFAKTOR_FLEET_PEACEFUL"),
        speed_war=js_int_var(html, "SPEEDFAKTOR_FLEET_WAR"),
        speed_holding=js_int_var(html, "SPEEDFAKTOR_FLEET_HOLDING"),
        moon_destruction_speed=js_int_var(html, "SPEED_FLEET_MOON_DESTRUCTION"),
    )


def _ships(html: str) -> dict[int, ShipFuelData]:
    raw = js_json_var(html, "shipsData")
    try:
        return {
            int(ship): ShipFuelData(int(d["fuelConsumption"]), int(d["speed"]))
            for ship, d in raw.items()
        }
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        raise GameError(f"unreadable shipsData: {exc}") from exc


def _origin(html: str) -> Coords:
    raw = js_json_var(html, "currentPlanet")
    try:
        return Coords(
            int(raw["galaxy"]), int(raw["system"]), int(raw["position"]), CoordsKind(raw["type"])
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise GameError(f"unreadable currentPlanet: {exc}") from exc


def parse_fleet_dispatch(html: str) -> FleetDispatchData:
    """Fuel inputs of the fleetdispatch HTML; `GameError` when a var is missing or unreadable."""
    return FleetDispatchData(
        rules=_rules(html),
        ships=_ships(html),
        origin=_origin(html),
        deuterium=js_int_var(html, "deuteriumOnPlanet"),
        empty_systems=js_int_var(html, "emptySystems"),
        inactive_systems=js_int_var(html, "inactiveSystems"),
    )


async def get_fleet_dispatch(
    client: GameClient, *, planet_id: int | None = None
) -> FleetDispatchData:
    """Fetch the fleetdispatch page of `planet_id` (None = selected planet) and parse it."""
    html = await client.get_html(endpoints.COMPONENT_FLEETDISPATCH, planet_id=planet_id)
    return parse_fleet_dispatch(html)

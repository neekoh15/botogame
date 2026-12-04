"""Exact deuterium cost of a fleet send, ported from the game's own fleetdispatch JS.

Port of `FleetHelper.calcDistance` / `calcDuration` / `calcConsumption` (the bundle the page
loads; `FleetDispatcher.getConsumption` feeds them). Float operations keep the JS order and
`Math.round` is half-up, so the result matches what the game shows and charges. Pure: every
input comes in `FleetDispatchData`, read from the page by `fuel_page`.

In the JS, `speedPercent` is the speed bar's step (1..10); `FleetOrder.speed` is 10..100.
"""

import math
from collections.abc import Mapping
from dataclasses import dataclass

from ogame_bot.game.contracts import Coords, FleetOrder, GameError, Mission, TechId

ERROR_KEY = "error"
INSUFFICIENT_FUEL = "insufficient_fuel"
"""`ActionResult.raw[ERROR_KEY]` of a send refused for lack of deuterium; `raw["needed"]` and
`raw["available"]` carry the amounts."""

_PEACEFUL = frozenset({Mission.TRANSPORT, Mission.DEPLOY, Mission.COLONIZE, Mission.EXPEDITION})
_WAR = frozenset(
    {
        Mission.ATTACK,
        Mission.UNION_ATTACK,
        Mission.ESPIONAGE,
        Mission.RECYCLE,
        Mission.MISSILE_ATTACK,
        Mission.ANOMALY_ENCOUNTER,
    }
)
_HOLDING_TIME_MISSIONS = frozenset({Mission.EXPEDITION, Mission.HOLD, Mission.ANOMALY_ENCOUNTER})
_SPEED_STEP_PERCENT = 10
_NO_SPEED_LIMIT = 1_000_000_000
_DURATION_SCALE = 35000
_SYSTEM_STEP = 5 * 19
_SYSTEM_BASE = 2700
_POSITION_STEP = 5
_POSITION_BASE = 1000
_SAME_SPOT = 5
_GALAXY_STEP = 20000
_HOLDING_DIVISOR = 10


@dataclass(frozen=True)
class ShipFuelData:
    """Per-ship `fuelConsumption` and `speed` from the page's `shipsData` (already player-tuned)."""

    consumption: int
    speed: int


@dataclass(frozen=True)
class FuelRules:
    """Universe constants the page declares (`MAX_GALAXY`, `DONUT_*`, `SPEEDFAKTOR_FLEET_*`...)."""

    max_galaxy: int
    max_system: int
    donut_galaxy: bool
    donut_system: bool
    speed_peaceful: int
    speed_war: int
    speed_holding: int
    moon_destruction_speed: int


@dataclass(frozen=True)
class FleetDispatchData:
    """Everything the fuel formula and its deuterium check need from one fleetdispatch page."""

    rules: FuelRules
    ships: Mapping[TechId, ShipFuelData]
    origin: Coords
    deuterium: int
    empty_systems: int = 0
    inactive_systems: int = 0


def _round_half_up(value: float) -> int:
    return math.floor(value + 0.5)


def _wrapped(diff: int, limit: int, donut: bool) -> int:
    around = abs(diff - limit)
    return around if donut and around < diff else diff


def distance(data: FleetDispatchData, target: Coords) -> int:
    """`FleetHelper.calcDistance` from the page's origin planet to `target`."""
    rules, origin = data.rules, data.origin
    diff_galaxy = abs(origin.galaxy - target.galaxy)
    diff_system = abs(origin.system - target.system)
    diff_position = abs(origin.position - target.position)
    if diff_galaxy:
        return _wrapped(diff_galaxy, rules.max_galaxy, rules.donut_galaxy) * _GALAXY_STEP
    if diff_system:
        delta = _wrapped(diff_system, rules.max_system, rules.donut_system)
        delta = max(delta - data.empty_systems - data.inactive_systems, 1)
        return delta * _SYSTEM_STEP + _SYSTEM_BASE
    if diff_position:
        return diff_position * _POSITION_STEP + _POSITION_BASE
    return _SAME_SPOT


def _speed_factor(rules: FuelRules, mission: Mission) -> int:
    if mission is Mission.DESTROY:
        return 1
    if mission in _PEACEFUL:
        return rules.speed_peaceful
    if mission in _WAR:
        return rules.speed_war
    return rules.speed_holding if mission is Mission.HOLD else 0


def _slowest_speed(data: FleetDispatchData, order: FleetOrder) -> int:
    speeds = [data.ships[ship].speed for ship in order.ships if data.ships[ship].speed]
    slowest = min(speeds, default=_NO_SPEED_LIMIT)
    if order.mission is Mission.DESTROY:
        return min(slowest, data.rules.moon_destruction_speed)
    return slowest


def _duration(distance_: int, max_speed: int, step: int, factor: int) -> int:
    """`FleetHelper.calcDuration`: seconds of one leg."""
    flight = _DURATION_SCALE / step * math.sqrt(distance_ * 10 / max_speed) + 10
    return max(_round_half_up(flight / factor), 1)


def _holding_hours(order: FleetOrder) -> int:
    if order.mission in _HOLDING_TIME_MISSIONS:
        return order.holding_hours or 0
    return 0


def fleet_fuel(data: FleetDispatchData, order: FleetOrder) -> int:
    """Deuterium the game charges to send `order` from the page's planet (`calcConsumption`).

    `GameError` when a ship of the order is missing from the page's `shipsData`.
    """
    unknown = [ship for ship in order.ships if ship not in data.ships]
    if unknown:
        raise GameError(f"ships {unknown} missing from the page's shipsData")
    factor = _speed_factor(data.rules, order.mission)
    dist = distance(data, order.target)
    step = order.speed / _SPEED_STEP_PERCENT
    duration = _duration(dist, _slowest_speed(data, order), step, factor)
    speed_value = max(0.5, duration * factor - 10)
    hours = _holding_hours(order)
    total = 0.0
    holding_costs = 0
    for ship, count in order.ships.items():
        info = data.ships[ship]
        ship_speed = _DURATION_SCALE / speed_value * math.sqrt(dist * 10 / info.speed)
        holding_costs += info.consumption * count * hours
        leg = ship_speed / 10 + 1
        total += max(info.consumption * count * dist / _DURATION_SCALE * leg * leg, 1)
    fuel = _round_half_up(total)
    return fuel + (max(holding_costs // _HOLDING_DIVISOR, 1) if hours > 0 else 0)

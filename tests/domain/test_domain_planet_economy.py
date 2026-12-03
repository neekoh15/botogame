"""Planet.economy(): the live economy the auto rules read."""

import asyncio

from ogame_bot.domain.account import Account
from ogame_bot.domain.planet import Planet, PlanetSpot
from ogame_bot.game.contracts import Coords, Resources
from ogame_bot.game.models import PerResource
from ogame_bot.planner.contracts import Amounts, PlanetParams, PlayerClass, QueueKind

PLANET_ID = 1
MAX_TEMPERATURE = 40


class _NoIncome:
    def per_second(self, *args, **kwargs):
        raise NotImplementedError


def _refreshed_planet(rules, make_port, resources: Resources) -> Planet:
    heads = (QueueKind.RESEARCH, QueueKind.BUILDING, QueueKind.SHIPYARD)
    account = Account(PlayerClass.COLLECTOR, rules, PLANET_ID, heads)
    spot = PlanetSpot(PLANET_ID, Coords(1, 2, 3), PlanetParams(8, MAX_TEMPERATURE))
    planet = Planet(spot, account, make_port(resources=resources), _NoIncome())
    account.add_planet(planet)
    asyncio.run(planet.refresh())
    return planet


def test_economy_is_none_until_capacity_is_known(rules, make_port):
    planet = _refreshed_planet(rules, make_port, Resources(metal=5, energy=-3))
    assert planet.economy() is None


def test_economy_carries_capacity_rate_energy_and_temperature(rules, make_port):
    resources = Resources(
        metal=5,
        energy=-12,
        storage=PerResource(100.0, 200.0, 300.0),
        production=PerResource(1.0, 2.0, 3.0),
    )
    economy = _refreshed_planet(rules, make_port, resources).economy()
    assert economy is not None
    assert economy.capacity == Amounts(100.0, 200.0, 300.0)
    assert economy.rate == Amounts(1.0, 2.0, 3.0)
    assert economy.energy == -12
    assert economy.max_temperature == MAX_TEMPERATURE


def test_economy_treats_an_unreported_rate_as_zero(rules, make_port):
    resources = Resources(storage=PerResource(100.0, 200.0, 300.0))
    economy = _refreshed_planet(rules, make_port, resources).economy()
    assert economy is not None
    assert economy.rate == Amounts()

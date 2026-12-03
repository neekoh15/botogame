"""CargoStandingOrder with an auto plan: the satellite batch is reserved, its planet yields."""

import asyncio
from dataclasses import dataclass, replace

from ogame_bot.domain.allocation import AllocationConfig
from ogame_bot.domain.standing import CargoStandingOrder
from ogame_bot.game.contracts import FleetStatus, Resources
from ogame_bot.planner.auto.contracts import AutoInputs, AutoPlan, AutoReason, AutoStep
from ogame_bot.planner.contracts import QueueKind
from ogame_bot.planner.paths import PathStep, auto_step_id

STORAGE = "metalStorage"
SATELLITE = "solarSatellite"
BATCH = 3
LEVELS = {"shipyard": 4, "combustionDriveTechnology": 2, "astrophysicsTechnology": 1}
CAP_CONFIG = AllocationConfig(max_find_override=10_000, cargo_margin=0.0)
RICH = Resources(1_000_000, 1_000_000, 1_000_000)
SHIPYARD_HEAD = (
    '[path]\nscope = "planet-1"\nversion = 1\n'
    '[[step]]\nid = "s1"\nitem = "cruiser"\nqueue = "shipyard"\ntarget = 5\n'
)
BUILDING_HEAD = (
    '[path]\nscope = "planet-1"\nversion = 1\n'
    '[[step]]\nid = "b1"\nitem = "metalMine"\nqueue = "building"\ntarget = 5\n'
)


@dataclass
class FakeFleet:
    async def fleet_status(self) -> FleetStatus:
        return FleetStatus(0, 4, 0, 3, {})


class SatellitePlanner:
    """Adds one satellite batch to planet 1's path, at `position`."""

    def __init__(self, position: int) -> None:
        self.position = position

    def plan(self, inputs: AutoInputs) -> AutoPlan:
        step = PathStep(auto_step_id(SATELLITE, BATCH), SATELLITE, QueueKind.SHIPYARD, BATCH)
        path = inputs.paths.planets[1]
        steps = list(path.steps)
        steps.insert(self.position, step)
        planets = {**inputs.paths.planets, 1: replace(path, steps=tuple(steps))}
        auto = AutoStep(1, step, AutoReason.ENERGY_DEFICIT)
        return AutoPlan(replace(inputs.paths, planets=planets), (auto,))


class StoragePlanner:
    """Puts an auto storage step at the head of planet 1's building queue."""

    def plan(self, inputs: AutoInputs) -> AutoPlan:
        step = PathStep(auto_step_id(STORAGE, 1), STORAGE, QueueKind.BUILDING, 1)
        path = inputs.paths.planets[1]
        planets = {**inputs.paths.planets, 1: replace(path, steps=(step, *path.steps))}
        auto = AutoStep(1, step, AutoReason.STORAGE_FOR_COST, "metalMine", 5)
        return AutoPlan(replace(inputs.paths, planets=planets), (auto,))


def _account(make_real_account, stock, planet_text, position=None):
    account, _ = make_real_account(LEVELS, stock, planet_text=planet_text)
    if position is not None:
        account.auto_planner = SatellitePlanner(position)
        asyncio.run(account.refresh())
    return account


def _cargo(account) -> int:
    orders = asyncio.run(CargoStandingOrder(FakeFleet(), CAP_CONFIG).run(account, 0.0))
    return sum(o.amount for o in orders if o.item == "transporterSmall")


def test_reserve_keeps_the_step_an_auto_storage_serves(make_real_account):
    def metal_left() -> float:
        account = _account(make_real_account, stock, BUILDING_HEAD)
        account.auto_planner = StoragePlanner()
        asyncio.run(account.refresh())
        return stock.metal - 2000 * _cargo(account)

    buildings = _account(make_real_account, RICH, BUILDING_HEAD).planets[1].buildings
    served, storage = buildings["metalMine"].cost(1), buildings[STORAGE].cost(1)
    # Without the served step in the reserve, two cargo ships fit; with it, only one.
    stock = Resources(int(storage.metal + served.metal / 2) + 4000, 1_000_000, 1_000_000)
    assert metal_left() >= served.metal + storage.metal


def test_planet_whose_shipyard_head_is_auto_gets_nothing(make_real_account):
    assert _cargo(_account(make_real_account, RICH, SHIPYARD_HEAD)) > 0
    assert _cargo(_account(make_real_account, RICH, SHIPYARD_HEAD, 0)) == 0


def test_planet_without_an_auto_plan_is_unaffected(make_real_account):
    assert _cargo(_account(make_real_account, RICH, BUILDING_HEAD)) > 0

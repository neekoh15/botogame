"""CargoStandingOrder allocation: the reserve for the paths, the cargo cap and the sinks."""

import asyncio
from dataclasses import dataclass

import pytest

from ogame_bot.domain.allocation import AllocationConfig, SinkTarget
from ogame_bot.domain.standing import CargoStandingOrder
from ogame_bot.game.contracts import FleetStatus, Resources
from ogame_bot.game.errors import GameError
from ogame_bot.planner.contracts import QueuedJob, QueueKind
from ogame_bot.planner.formulas.costs import cost_at

UNLOCKED = {"shipyard": 4, "combustionDriveTechnology": 2, "impulseDriveTechnology": 3}
ASTRO = {"astrophysicsTechnology": 1}
BASE = {**UNLOCKED, **ASTRO}
RESEARCH_PATH = (
    '[path]\nscope = "research"\nversion = 1\n'
    '[[step]]\nid = "r1"\nitem = "energyTechnology"\nqueue = "research"\ntarget = 5\n'
)
BUILDING_PATH = (
    '[path]\nscope = "planet-1"\nversion = 1\n'
    '[[step]]\nid = "b1"\nitem = "metalMine"\nqueue = "building"\ntarget = 5\n'
)
RICH = Resources(10_000_000, 10_000_000, 10_000_000)
# 3 slots: the cap is 3 x max_find x 11/6 = 5.5 x max_find; with this override, 55,000 capacity,
# which is 11 small cargo ships of 5,000.
CAP_CONFIG = AllocationConfig(max_find_override=10_000, cargo_margin=0.0)
CAP_SHIPS = 11


@dataclass
class FakeFleet:
    status: FleetStatus

    async def fleet_status(self) -> FleetStatus:
        return self.status


def _run(account, config=CAP_CONFIG):
    fleet = FakeFleet(FleetStatus(0, 4, 0, 3, {}))
    return asyncio.run(CargoStandingOrder(fleet, config).run(account, 0.0))


def _account(make_real_account, stock, levels=None, **paths):
    return make_real_account({**BASE, **(levels or {})}, stock, **paths)


def _built(orders, key) -> int:
    return sum(o.amount for o in orders if o.item == key)


@pytest.mark.parametrize(
    ("crystal_above_reserve", "ships"),
    [(1999, 0), (2000, 1), (4999, 2)],
)
def test_cargo_spends_only_what_is_above_the_research_reserve(
    make_real_account, crystal_above_reserve, ships
):
    account, _ = _account(make_real_account, Resources(), research_text=RESEARCH_PATH)
    reserve = account.research["energyTechnology"].next_cost()
    stock = Resources(1_000_000, int(reserve.crystal) + crystal_above_reserve, 1_000_000)
    account, _ = _account(make_real_account, stock, research_text=RESEARCH_PATH)
    assert _built(_run(account), "transporterSmall") == ships
    assert stock.crystal - 2000 * ships >= reserve.crystal


def test_building_head_of_the_planet_reserves_too(make_real_account):
    account, _ = _account(make_real_account, Resources(), planet_text=BUILDING_PATH)
    reserve = account.planets[1].buildings["metalMine"].next_cost()
    stock = Resources(int(reserve.metal) + 1999, 1_000_000, 1_000_000)
    account, _ = _account(make_real_account, stock, planet_text=BUILDING_PATH)
    assert _built(_run(account), "transporterSmall") == 0


def _running_energy(make_real_account, crystal, research_text):
    """Energy at level 1 with level 2 running in the research queue."""
    stock = Resources(1_000_000, crystal, 1_000_000)
    account, port = _account(
        make_real_account, stock, {"energyTechnology": 1}, research_text=research_text
    )
    port.queued = (QueuedJob(QueueKind.RESEARCH, 1, "energyTechnology", 2, 60.0),)
    asyncio.run(account.refresh())
    return account


@pytest.mark.parametrize(("crystal_above_reserve", "ships"), [(1999, 0), (2000, 1)])
def test_a_running_head_reserves_the_cost_of_the_following_step(
    make_real_account, real_rules, crystal_above_reserve, ships
):
    following = cost_at(real_rules.spec("energyTechnology"), 3)  # level 2 is running
    crystal = int(following.crystal) + crystal_above_reserve
    account = _running_energy(make_real_account, crystal, RESEARCH_PATH)
    assert _built(_run(account), "transporterSmall") == ships


def test_a_running_head_with_no_following_step_reserves_nothing(make_real_account):
    last_level = RESEARCH_PATH.replace("target = 5", "target = 2")
    account = _running_energy(make_real_account, 3000, last_level)
    assert _built(_run(account), "transporterSmall") == 1


@pytest.mark.parametrize(
    ("docked", "ordered"),
    [(0, CAP_SHIPS), (4, CAP_SHIPS - 4), (CAP_SHIPS - 1, 1), (CAP_SHIPS, 0), (CAP_SHIPS + 3, 0)],
)
def test_cargo_stops_at_the_cap_and_never_overshoots_it(make_real_account, docked, ordered):
    account, _ = _account(make_real_account, RICH, {"transporterSmall": docked})
    assert _built(_run(account), "transporterSmall") == ordered


def test_per_ship_capacity_grows_with_hyperspace_technology(make_real_account):
    account, _ = _account(make_real_account, RICH, {"hyperspaceTechnology": 2})
    # 5000 x 1.10 = 5500 per ship: 55,000 / 5,500 = 10 ships
    assert _built(_run(account), "transporterSmall") == 10


def test_sinks_wait_for_the_cap_and_fill_in_list_order_within_the_surplus(make_real_account):
    sinks = (SinkTarget("colonyShip", 1), SinkTarget("solarSatellite", 5))
    config = AllocationConfig(max_find_override=10_000, cargo_margin=0.0, shipyard_sinks=sinks)
    # metal for 5 cargo ships only: the cap is not reached, so no sink is touched
    poor = Resources(10_000, 25_000, 1_000_000)
    below_cap, _ = _account(make_real_account, poor, {"transporterSmall": 1})
    assert {o.item for o in _run(below_cap, config)} == {"transporterSmall"}
    stock = Resources(10_000_000, 25_000, 1_000_000)
    at_cap, _ = _account(make_real_account, stock, {"transporterSmall": CAP_SHIPS})
    orders = _run(at_cap, config)
    # the colony ship takes 20,000 crystal first; the 5,000 left buy 2 satellites
    assert [(o.item, o.amount) for o in orders] == [("colonyShip", 1), ("solarSatellite", 2)]


def test_a_sink_already_at_its_target_is_not_built_again(make_real_account):
    sinks = (SinkTarget("solarSatellite", 2),)
    config = AllocationConfig(max_find_override=10_000, cargo_margin=0.0, shipyard_sinks=sinks)
    levels = {"transporterSmall": CAP_SHIPS, "solarSatellite": 2}
    account, _ = _account(make_real_account, RICH, levels)
    assert _run(account, config) == ()


def test_unreadable_fleet_status_builds_neither_pathfinders_nor_cargo(make_real_account):
    class BrokenFleet:
        async def fleet_status(self):
            raise GameError("no fleetdispatch")

    account, port = _account(make_real_account, RICH)
    assert asyncio.run(CargoStandingOrder(BrokenFleet()).run(account, 0.0)) == ()
    assert port.calls == []

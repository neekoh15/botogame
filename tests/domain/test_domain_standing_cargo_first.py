"""Cargo first: cargo ships take the whole stock before the paths until the cargo cap."""

import asyncio
from dataclasses import dataclass

import pytest

from ogame_bot.domain.allocation import AllocationConfig
from ogame_bot.domain.manifest import parse_allocation
from ogame_bot.domain.path_runner import AccountRunner
from ogame_bot.domain.standing import CargoStandingOrder
from ogame_bot.game.contracts import FleetStatus, Resources
from ogame_bot.planner.errors import DataFileError

ASTRO = {"astrophysicsTechnology": 1}
SMALL = {"roboticsFactory": 2, "shipyard": 2, "combustionDriveTechnology": 2, **ASTRO}
LARGE = {"roboticsFactory": 2, "shipyard": 4, "combustionDriveTechnology": 6, **ASTRO}
RESEARCH_PATH = (
    '[path]\nscope = "research"\nversion = 1\n'
    '[[step]]\nid = "r1"\nitem = "energyTechnology"\nqueue = "research"\ntarget = 5\n'
)
SHIPYARD_PATH = (
    '[path]\nscope = "planet-1"\nversion = 1\n'
    '[[step]]\nid = "b1"\nitem = "shipyard"\nqueue = "building"\ntarget = 8\n'
)
RICH = Resources(10_000_000, 10_000_000, 10_000_000)
# 3 slots, no margin, 10,000 max find: the cap is 55,000 capacity = 11 small cargo
CAP = dict(max_find_override=10_000, cargo_margin=0.0)


@dataclass
class FakeFleet:
    async def fleet_status(self) -> FleetStatus:
        return FleetStatus(0, 4, 0, 3, {})


class NullRecorder:
    def record_done(self, ref) -> None: ...

    def record_units(self, ref, built) -> None: ...


def _run(account, **config):
    order = CargoStandingOrder(FakeFleet(), AllocationConfig(**CAP, **config))
    return asyncio.run(order.run(account, 0.0)), order


def _amounts(orders):
    return [(o.item, o.amount) for o in orders]


def _research_only_stock(account) -> Resources:
    """Metal plus 1,999 crystal above the research step's cost: not enough for one small cargo
    (2,000 crystal) once the reserve is kept, enough for one with the whole stock."""
    cost = account.research["energyTechnology"].next_cost()
    return Resources(100_000, int(cost.crystal) + 1999, int(cost.deuterium))


def test_cargo_first_spends_the_stock_the_paths_reserve(make_real_account):
    account, _ = make_real_account(SMALL, RICH, research_text=RESEARCH_PATH)
    stock = _research_only_stock(account)
    off, _ = make_real_account(SMALL, stock, research_text=RESEARCH_PATH)
    on, _ = make_real_account(SMALL, stock, research_text=RESEARCH_PATH)
    assert _run(off)[0] == ()
    orders, order = _run(on, cargo_first=True)
    assert _amounts(orders) == [("transporterSmall", 1)]
    assert order.priority is not None


@pytest.mark.parametrize(
    ("levels", "key", "limit"),
    [(SMALL, "transporterSmall", 200), (LARGE, "transporterLarge", 100)],
)
def test_one_order_is_capped_per_ship_type(make_real_account, levels, key, limit):
    account, _ = make_real_account(levels, RICH)
    config = {"max_find_override": 10_000_000, "cargo_margin": 0.0}
    order = CargoStandingOrder(FakeFleet(), AllocationConfig(**config))
    assert _amounts(asyncio.run(order.run(account, 0.0))) == [(key, limit)]


def test_the_order_cap_is_configurable(make_real_account):
    account, _ = make_real_account(SMALL, RICH)
    orders, _ = _run(account, max_per_order={"transporterSmall": 4, "transporterLarge": 100})
    assert _amounts(orders) == [("transporterSmall", 4)]


def test_at_the_cap_cargo_first_behaves_like_off(make_real_account):
    stock = Resources(10_000_000, 10_000_000, 10_000_000)
    account, _ = make_real_account({**SMALL, "transporterSmall": 11}, stock)
    orders, order = _run(account, cargo_first=True)
    assert orders == ()
    assert order.priority is None


def test_cargo_first_holds_back_a_shipyard_upgrade_and_off_does_not(make_real_account):
    def calls(cargo_first):
        account, port = make_real_account(LARGE, RICH, planet_text=SHIPYARD_PATH)
        order = CargoStandingOrder(FakeFleet(), AllocationConfig(**CAP, cargo_first=cargo_first))
        runner = AccountRunner(account, NullRecorder(), standing=[order], vetoes=[order])
        asyncio.run(runner.advance(0.0))
        return [c for c in port.calls if c[0] == "build_building"]

    assert calls(cargo_first=True) == []
    assert calls(cargo_first=False) == [("build_building", "shipyard", 1)]


def test_a_shipyard_level_the_better_cargo_ship_needs_is_not_held_back(make_real_account):
    levels = {
        "roboticsFactory": 2,
        "shipyard": 3,
        "combustionDriveTechnology": 6,
        **ASTRO,
    }  # large needs shipyard 4
    account, port = make_real_account(levels, RICH, planet_text=SHIPYARD_PATH)
    order = CargoStandingOrder(FakeFleet(), AllocationConfig(**CAP, cargo_first=True))
    runner = AccountRunner(account, NullRecorder(), standing=[order], vetoes=[order])
    asyncio.run(runner.advance(0.0))
    assert ("build_building", "shipyard", 1) in port.calls


def test_cargo_first_config_is_a_bool_defaulting_to_false():
    base = "[allocation]\n{}\n"
    assert parse_allocation("").cargo_first is False
    assert parse_allocation(base.format("cargo_first = true")).cargo_first is True
    with pytest.raises(DataFileError):
        parse_allocation(base.format('cargo_first = "yes"'))


def test_max_per_order_config_defaults_overrides_and_validates():
    def parse(body):
        return parse_allocation(f"[allocation]\nmax_per_order = {body}\n").max_per_order

    assert parse_allocation("").max_per_order == {"transporterSmall": 200, "transporterLarge": 100}
    assert parse("{ transporterLarge = 50 }") == {"transporterSmall": 200, "transporterLarge": 50}
    for bad in ("{ transporterSmall = 0 }", "{ transporterSmall = 1.5 }", "{ explorer = 3 }", "5"):
        with pytest.raises(DataFileError):
            parse(bad)

"""Cargo share: cargo spends only a share of each planet's production while it has priority."""

import asyncio
from dataclasses import dataclass

import pytest

from ogame_bot.domain.allocation import AllocationConfig
from ogame_bot.domain.cargo_budget import BUDGET_CLAMP_SECONDS, CargoBudget
from ogame_bot.domain.manifest import parse_allocation
from ogame_bot.domain.standing import CargoStandingOrder
from ogame_bot.game.contracts import FleetStatus, Resources
from ogame_bot.planner.errors import DataFileError
from ogame_bot.planner.states import Amounts

RATE = Amounts(10.0, 5.0, 1.0)
HOUR = 3600.0
SMALL = {
    "roboticsFactory": 2,
    "shipyard": 2,
    "combustionDriveTechnology": 2,
    "astrophysicsTechnology": 1,
}
RICH = Resources(10_000_000, 10_000_000, 10_000_000)
# a small cargo costs 2,000 metal + 2,000 crystal; no cap reached (11 ships fit)
CAP = dict(max_find_override=10_000, cargo_margin=0.0, cargo_first=True)


def test_budget_accrues_share_of_rate_times_elapsed():
    budget = CargoBudget(0.4)
    budget.accrue(1, RATE, 100.0)
    budget.accrue(1, RATE, 200.0)
    assert budget.available(1, RICH_AMOUNTS) == Amounts(400.0, 200.0, 40.0)


def test_first_sight_accrues_nothing():
    budget = CargoBudget(0.4)
    budget.accrue(1, RATE, 5_000.0)
    assert budget.available(1, RICH_AMOUNTS) == Amounts()


def test_budget_clamps_at_six_hours_of_the_share():
    budget = CargoBudget(0.5)
    budget.accrue(1, RATE, 0.0)
    budget.accrue(1, RATE, 100 * HOUR)
    assert budget.available(1, RICH_AMOUNTS) == Amounts(
        5.0 * BUDGET_CLAMP_SECONDS, 2.5 * BUDGET_CLAMP_SECONDS, 0.5 * BUDGET_CLAMP_SECONDS
    )


def test_available_never_exceeds_stock_and_spend_subtracts():
    budget = CargoBudget(1.0)
    budget.accrue(1, RATE, 0.0)
    budget.accrue(1, RATE, 100.0)
    assert budget.available(1, Amounts(300.0, 9_999.0, 0.0)) == Amounts(300.0, 500.0, 0.0)
    budget.spend(1, Amounts(400.0, 100.0, 0.0))
    assert budget.available(1, RICH_AMOUNTS) == Amounts(600.0, 400.0, 100.0)


RICH_AMOUNTS = Amounts(1e12, 1e12, 1e12)


@dataclass
class FakeFleet:
    async def fleet_status(self) -> FleetStatus:
        return FleetStatus(0, 4, 0, 3, {})


def _tick(order, account, now):
    return asyncio.run(order.run(account, now))


def _ships(orders):
    return sum(o.amount for o in orders)


def test_cargo_spend_is_limited_by_the_share_budget(make_real_account):
    account, _ = make_real_account(SMALL, RICH)
    account.planets[1].capacity = RICH_AMOUNTS
    account.planets[1].rate = Amounts(1.0, 1.0, 0.0)
    order = CargoStandingOrder(FakeFleet(), AllocationConfig(cargo_share=0.5, **CAP))
    assert _tick(order, account, 0.0) == ()  # first sight: nothing accrued
    # 8,000 s x 0.5 x 1/s = 4,000 metal and crystal: two small cargo, not the 10M stock
    assert _ships(_tick(order, account, 8_000.0)) == 2
    # the budget was spent: nothing more until it grows again
    assert _tick(order, account, 8_000.0) == ()


def test_share_one_spends_the_whole_stock(make_real_account):
    account, _ = make_real_account(SMALL, RICH)
    account.planets[1].capacity = RICH_AMOUNTS
    order = CargoStandingOrder(FakeFleet(), AllocationConfig(cargo_share=1.0, **CAP))
    assert _ships(_tick(order, account, 0.0)) == 11


def test_unreadable_rate_orders_no_cargo(make_real_account):
    account, _ = make_real_account(SMALL, RICH)
    account.planets[1].capacity = None
    order = CargoStandingOrder(FakeFleet(), AllocationConfig(cargo_share=0.5, **CAP))
    assert _tick(order, account, 0.0) == ()
    assert _tick(order, account, 8_000.0) == ()


@pytest.mark.parametrize("value", ["0", "1.5", "-0.2", '"half"', "true"])
def test_invalid_share_is_rejected(value):
    with pytest.raises(DataFileError, match="cargo_share"):
        parse_allocation(f"[allocation]\ncargo_share = {value}\n")


def test_valid_share_is_parsed():
    assert parse_allocation("[allocation]\ncargo_share = 0.4\n").cargo_share == 0.4

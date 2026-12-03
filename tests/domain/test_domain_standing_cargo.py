"""CargoStandingOrder: when it is active and how many pathfinders and cargo ships it orders."""

import asyncio
from dataclasses import dataclass

import pytest

from ogame_bot.domain.standing import CargoStandingOrder
from ogame_bot.game.contracts import FleetStatus, Resources
from ogame_bot.game.errors import GameError
from ogame_bot.planner.contracts import QueuedJob, QueueKind

SMALL_UNLOCKED = {"shipyard": 2, "combustionDriveTechnology": 2}
LARGE_UNLOCKED = {"shipyard": 4, "combustionDriveTechnology": 6}
EXPLORER_UNLOCKED = {"shipyard": 5, "hyperspaceDriveTechnology": 2, "shieldingTechnology": 4}
ASTRO = {"astrophysicsTechnology": 1}
RICH = Resources(metal=1_000_000, crystal=1_000_000, deuterium=1_000_000)


@dataclass
class FakeFleet:
    status: FleetStatus

    async def fleet_status(self) -> FleetStatus:
        return self.status


def _fleet(expeditions_max=3, fleets_max=4, expeditions_used=0) -> FakeFleet:
    return FakeFleet(FleetStatus(0, fleets_max, expeditions_used, expeditions_max, {}))


def _run(account, fleet=None):
    return asyncio.run(CargoStandingOrder(fleet or _fleet()).run(account, 0.0))


def test_inactive_below_astrophysics_1(make_real_account):
    account, port = make_real_account({**SMALL_UNLOCKED}, RICH)
    assert _run(account) == ()
    assert port.calls == []


@pytest.mark.parametrize(
    "queued",
    [
        QueuedJob(QueueKind.SHIPYARD, 1, "transporterSmall", 5, 60.0),
        QueuedJob(QueueKind.BUILDING, 1, "shipyard", 3, 60.0),
        QueuedJob(QueueKind.BUILDING, 1, "naniteFactory", 1, 60.0),
    ],
)
def test_inactive_when_shipyard_busy_or_upgrading(make_real_account, queued):
    account, port = make_real_account({**SMALL_UNLOCKED, **ASTRO}, RICH)
    port.queued = (queued,)
    asyncio.run(account.refresh())
    assert _run(account) == ()
    assert port.calls == []


def test_other_building_upgrade_does_not_block(make_real_account):
    account, port = make_real_account({**SMALL_UNLOCKED, **ASTRO}, RICH)
    port.queued = (QueuedJob(QueueKind.BUILDING, 1, "metalMine", 3, 60.0),)
    asyncio.run(account.refresh())
    assert [o.item for o in _run(account)] == ["transporterSmall"]


def test_small_cargo_until_large_is_unlocked_then_large(make_real_account):
    small, _ = make_real_account({**SMALL_UNLOCKED, **ASTRO}, RICH)
    large, _ = make_real_account({**LARGE_UNLOCKED, **ASTRO}, RICH)
    assert [o.item for o in _run(small)] == ["transporterSmall"]
    assert [o.item for o in _run(large)] == ["transporterLarge"]


def test_cargo_is_as_many_as_the_stock_affords(make_real_account):
    stock = Resources(metal=13_000, crystal=15_000)  # small costs 2000/2000: 6 by metal
    account, port = make_real_account({**SMALL_UNLOCKED, **ASTRO}, stock)
    orders = _run(account)
    assert [(o.item, o.amount) for o in orders] == [("transporterSmall", 6)]
    assert port.calls == [("build_units", "transporterSmall", 6)]


def test_nothing_when_not_even_one_is_affordable(make_real_account):
    stock = Resources(metal=1999, crystal=5000)
    account, port = make_real_account({**SMALL_UNLOCKED, **ASTRO}, stock)
    assert _run(account) == ()
    assert port.calls == []


def test_pathfinder_top_up_is_slots_minus_docked_and_in_flight(make_real_account):
    levels = {**EXPLORER_UNLOCKED, **ASTRO, "explorer": 1}
    account, _ = make_real_account(levels, RICH)
    # slots = min(5 expedition, 4 fleet) = 4; 1 docked + 2 in flight -> 1 wanted
    orders = _run(account, _fleet(expeditions_max=5, fleets_max=4, expeditions_used=2))
    assert [(o.item, o.amount) for o in orders][0] == ("explorer", 1)


def test_unreadable_fleet_status_skips_pathfinders_but_still_builds_cargo(make_real_account):
    class BrokenFleet:
        async def fleet_status(self):
            raise GameError("no fleetdispatch")

    levels = {**EXPLORER_UNLOCKED, **ASTRO, "combustionDriveTechnology": 2}
    account, _ = make_real_account(levels, RICH)
    assert [o.item for o in _run(account, BrokenFleet())] == ["transporterSmall"]


def test_pathfinders_are_capped_by_the_stock_and_cargo_gets_the_rest(make_real_account):
    levels = {**EXPLORER_UNLOCKED, **ASTRO, "combustionDriveTechnology": 2}
    stock = Resources(metal=20_000, crystal=40_000, deuterium=16_000)  # explorer 8000/15000/8000
    account, _ = make_real_account(levels, stock)
    orders = _run(account, _fleet(expeditions_max=5, fleets_max=5))
    # 2 explorers affordable (< 5 wanted); left 4000 metal, 10000 crystal -> 2 small cargo
    assert [(o.item, o.amount) for o in orders] == [("explorer", 2), ("transporterSmall", 2)]


def test_no_cargo_order_when_neither_cargo_ship_is_unlocked(make_real_account):
    account, port = make_real_account({"shipyard": 1, **ASTRO}, RICH)
    assert _run(account) == ()
    assert port.calls == []


def test_pathfinder_top_up_only_on_the_planet_the_fleet_status_reads(make_real_account):
    levels = {**EXPLORER_UNLOCKED, **ASTRO, "combustionDriveTechnology": 2}
    account, _ = make_real_account(levels, RICH)
    account.research_planet_id = 99  # planet 1 is not the home planet
    assert [o.item for o in _run(account)] == ["transporterSmall"]

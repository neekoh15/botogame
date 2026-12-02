"""Planet refresh/busy/state and Account composition (world view, snapshot, progress)."""

import asyncio

import pytest

from ogame_bot.domain.account import Account
from ogame_bot.domain.planet import Planet, PlanetSpot
from ogame_bot.game.contracts import Coords, Resources
from ogame_bot.planner.contracts import (
    Amounts,
    Path,
    PathStep,
    PlanetParams,
    PlayerClass,
    QueuedJob,
    QueueKind,
    StepRef,
)

LAB_ID = 1
COLONY_ID = 2


class _NoIncome:
    def per_second(self, *args, **kwargs):
        raise NotImplementedError


def _planet(account: Account, planet_id: int, port) -> Planet:
    spot = PlanetSpot(planet_id, Coords(1, 2, planet_id), PlanetParams(8, 40))
    planet = Planet(spot, account, port, _NoIncome())
    account.add_planet(planet)
    return planet


@pytest.fixture
def account(rules, make_port) -> Account:
    heads = (QueueKind.RESEARCH, QueueKind.BUILDING, QueueKind.SHIPYARD)
    acc = Account(PlayerClass.COLLECTOR, rules, LAB_ID, heads)
    lab_port = make_port(
        levels={"metalMine": 7, "researchLaboratory": 5, "energyTechnology": 3, "shipyard": 2},
        resources=Resources(metal=1000, crystal=500, deuterium=100),
        queued=[QueuedJob(QueueKind.RESEARCH, LAB_ID, "laserTechnology", 1, 60.0)],
    )
    colony_port = make_port(
        levels={"metalMine": 2, "fighterLight": 4, "rocketLauncher": 9},
        resources=Resources(metal=50),
        queued=[
            QueuedJob(QueueKind.RESEARCH, COLONY_ID, "laserTechnology", 1, 60.0),
            QueuedJob(QueueKind.SHIPYARD, COLONY_ID, "fighterLight", 3, 30.0),
        ],
    )
    _planet(acc, LAB_ID, lab_port)
    _planet(acc, COLONY_ID, colony_port)
    asyncio.run(acc.refresh())
    return acc


def test_refresh_reads_stock_levels_units_and_queues(account):
    colony = account.planet(COLONY_ID)
    assert colony.stock == Amounts(50.0, 0.0, 0.0)
    assert colony.buildings["metalMine"].level == 2
    assert colony.ships["fighterLight"].amount == 4
    assert colony.defenses["rocketLauncher"].amount == 9
    assert colony.item("fighterLight") is colony.ships["fighterLight"]
    with pytest.raises(KeyError):
        colony.item("energyTechnology")  # research is not a planet item


def test_busy_follows_the_cached_queues(account):
    colony = account.planet(COLONY_ID)
    assert colony.busy(QueueKind.SHIPYARD)
    assert not colony.busy(QueueKind.BUILDING)


def test_busy_does_not_see_jobs_started_after_the_refresh(account):
    colony = account.planet(COLONY_ID)
    colony.port.queued = (QueuedJob(QueueKind.BUILDING, COLONY_ID, "metalMine", 3, 5.0),)
    assert not colony.busy(QueueKind.BUILDING)
    asyncio.run(colony.refresh())
    assert colony.busy(QueueKind.BUILDING)


def test_planet_state_separates_buildings_from_units(account):
    state = account.planet(COLONY_ID).state()
    assert state.buildings["metalMine"] == 2
    assert state.units == {"fighterLight": 4, "rocketLauncher": 9}
    assert "energyTechnology" not in state.buildings


def test_world_view_keeps_research_apart_from_planet_levels(account):
    view = account.world_view()
    assert view.research_levels["energyTechnology"] == 3
    assert "energyTechnology" not in view.planets[LAB_ID].levels
    assert view.planets[LAB_ID].levels["metalMine"] == 7
    assert view.planets[COLONY_ID].levels["fighterLight"] == 4
    assert view.planets[COLONY_ID].stock == Amounts(50.0, 0.0, 0.0)
    assert (view.research_planet_id, view.player_class) == (LAB_ID, PlayerClass.COLLECTOR)


def test_world_view_busy_flags(account):
    view = account.world_view()
    assert view.research_busy
    assert view.planets[COLONY_ID].busy == frozenset({QueueKind.SHIPYARD})
    assert view.planets[LAB_ID].busy == frozenset()  # research is not a planet queue


def test_research_busy_reads_the_lab_planet_only(account):
    account.planet(LAB_ID).port.queued = ()
    asyncio.run(account.planet(LAB_ID).refresh())
    # the colony still lists the account-wide research job, but the lab planet decides
    assert not account.research_busy()


def test_snapshot_lists_research_jobs_once(account):
    snapshot = account.snapshot(100.0)
    research = [j for j in snapshot.queued if j.queue is QueueKind.RESEARCH]
    assert [j.planet_id for j in research] == [LAB_ID]
    assert len(snapshot.queued) == 2
    assert snapshot.levels_for(LAB_ID)["energyTechnology"] == 3


def test_research_context_uses_the_lab_planet_port_and_levels(account):
    ctx = account.research_context()
    assert ctx.port is account.planet(LAB_ID).port
    assert ctx.levels()["researchLaboratory"] == 5
    assert ctx.levels()["energyTechnology"] == 3


def test_unknown_planet_and_duplicate_planet_are_errors(account, make_port):
    with pytest.raises(KeyError):
        account.planet(99)
    with pytest.raises(ValueError):
        _planet(account, LAB_ID, make_port())


def test_path_set_needs_a_research_path(account):
    with pytest.raises(ValueError):
        account.path_set()


def test_progress_is_recorded_on_the_owning_path(account):
    research_ref = StepRef("research", "r1")
    ship_ref = StepRef(f"planet-{COLONY_ID}", "s1")
    account.mark_done(research_ref)
    account.add_units(ship_ref, 5)
    account.add_units(ship_ref, 2)
    account.mark_done(ship_ref)
    assert account.research_progress.done == {research_ref}
    colony_progress = account.planet(COLONY_ID).progress
    assert colony_progress.units_built[ship_ref] == 7
    assert colony_progress.done == {ship_ref}
    assert account.planet(LAB_ID).progress.done == frozenset()


def test_world_view_carries_the_item_the_building_queue_runs(account):
    colony = account.planet(COLONY_ID)
    colony.port.queued = (QueuedJob(QueueKind.BUILDING, COLONY_ID, "shipyard", 3, 5.0),)
    asyncio.run(colony.refresh())
    view = account.world_view()
    assert view.planets[COLONY_ID].building_item == "shipyard"
    assert view.planets[LAB_ID].building_item is None


def test_progress_merges_the_world_with_the_recorded_steps(account):
    account.research_path = Path(
        "research",
        1,
        (
            PathStep("r1", "energyTechnology", QueueKind.RESEARCH, 3),
            PathStep("r2", "laserTechnology", QueueKind.RESEARCH, 1),
        ),
    )
    account.planet(COLONY_ID).path = Path(
        f"planet-{COLONY_ID}",
        1,
        (
            PathStep("b1", "metalMine", QueueKind.BUILDING, 5),
            PathStep("s1", "fighterLight", QueueKind.SHIPYARD, 10),
        ),
    )
    account.mark_done(StepRef("research", "r2"))  # recorded only: the world has no laser yet
    account.add_units(StepRef(f"planet-{COLONY_ID}", "s1"), 6)
    progress = account.progress()
    assert StepRef("research", "r1") in progress.done  # level 3 seen in the world
    assert StepRef("research", "r2") in progress.done
    assert StepRef(f"planet-{COLONY_ID}", "b1") not in progress.done  # mine is level 2 of 5
    assert progress.units_built[StepRef(f"planet-{COLONY_ID}", "s1")] == 6

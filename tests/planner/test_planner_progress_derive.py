"""derive_progress: prefix per (path, queue), snapshot wins, recorded counts only in the prefix."""

from ogame_bot.planner.paths import Path, PathSet, PathSetProgress, PathStep, StepRef
from ogame_bot.planner.progress import derive_progress
from ogame_bot.planner.states import QueueKind

B1 = StepRef("planet-1", "b1")
B2 = StepRef("planet-1", "b2")
S1 = StepRef("planet-1", "s1")
R1 = StepRef("research", "r1")
R2 = StepRef("research", "r2")


def _paths() -> PathSet:
    planet = Path(
        "planet-1",
        1,
        (
            PathStep("b1", "metalMine", QueueKind.BUILDING, 5),
            PathStep("b2", "crystalMine", QueueKind.BUILDING, 5),
            PathStep("s1", "smallCargo", QueueKind.SHIPYARD, 10),
        ),
    )
    research = Path(
        "research",
        1,
        (
            PathStep("r1", "energyTechnology", QueueKind.RESEARCH, 2),
            PathStep("r2", "laserTechnology", QueueKind.RESEARCH, 3),
        ),
    )
    return PathSet(research, {1: planet})


def test_unfinished_building_does_not_block_finished_shipyard(make_snapshot, make_planet):
    snapshot = make_snapshot([make_planet(1, buildings={"metalMine": 2}, units={"smallCargo": 10})])
    progress = derive_progress(_paths(), snapshot, PathSetProgress())
    assert progress.done == {S1}


def test_levels_make_a_prefix_and_a_gap_stops_it(make_snapshot, make_planet):
    snapshot = make_snapshot(
        [make_planet(1, buildings={"crystalMine": 9})], research={"energyTechnology": 2}
    )
    progress = derive_progress(_paths(), snapshot, PathSetProgress())
    # b2 is satisfied by the snapshot but b1 is not, so b2 is not done; r1 is done, r2 is not.
    assert progress.done == {R1}


def test_units_built_is_max_of_record_and_snapshot_capped(make_snapshot, make_planet):
    snapshot = make_snapshot([make_planet(1, units={"smallCargo": 4})])
    recorded = PathSetProgress(units_built={S1: 7})
    assert derive_progress(_paths(), snapshot, recorded).units_built == {S1: 7}
    recorded = PathSetProgress(units_built={S1: 99})
    result = derive_progress(_paths(), snapshot, recorded)
    assert result.units_built == {S1: 10}
    assert S1 in result.done


def test_recorded_done_counts_inside_prefix_only(make_snapshot):
    recorded = PathSetProgress(done=frozenset({B1, B2, R2}))
    progress = derive_progress(_paths(), make_snapshot(), recorded)
    # b1 and b2 form a prefix; r2 is recorded but r1 (earlier, same queue) is not done.
    assert progress.done == {B1, B2}


def test_recorded_done_shipyard_step_reports_target_units(make_snapshot):
    recorded = PathSetProgress(done=frozenset({S1}))
    progress = derive_progress(_paths(), make_snapshot(), recorded)
    assert S1 in progress.done
    assert progress.units_built[S1] == 10


def test_planet_path_without_planet_in_snapshot_is_skipped(make_snapshot, make_planet):
    snapshot = make_snapshot([make_planet(2)], research_planet_id=2)
    progress = derive_progress(_paths(), snapshot, PathSetProgress(done=frozenset({B1, S1})))
    assert progress.done == frozenset()
    assert progress.units_built == {}

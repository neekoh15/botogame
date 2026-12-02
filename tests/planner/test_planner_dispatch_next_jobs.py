"""next_jobs and blocked_heads on small inline rules."""

import pytest

from ogame_bot.game.models import Cost, TechCategory
from ogame_bot.planner.dispatch import (
    PlanetView,
    WorldView,
    blocked_heads,
    next_jobs,
    view_after_start,
)
from ogame_bot.planner.paths import Path, PathSet, PathSetProgress, PathStep, StepRef
from ogame_bot.planner.specs import (
    FormulaConstants,
    GameRules,
    ItemSpec,
    PlayerClass,
    UniverseParams,
)
from ogame_bot.planner.states import Amounts, QueueKind
from ogame_bot.planner.timeline import WaitReason

B, R, S = QueueKind.BUILDING, QueueKind.RESEARCH, QueueKind.SHIPYARD
LAB, YARD, NANITE = "researchLaboratory", "shipyard", "naniteFactory"


def _rules() -> GameRules:
    items = {
        "mine": ItemSpec("mine", TechCategory.BUILDING, Cost(100, 0), factor=2.0),
        "other": ItemSpec("other", TechCategory.BUILDING, Cost(100, 0)),
        LAB: ItemSpec(LAB, TechCategory.BUILDING, Cost(50, 0)),
        YARD: ItemSpec(YARD, TechCategory.BUILDING, Cost(50, 0)),
        NANITE: ItemSpec(NANITE, TechCategory.BUILDING, Cost(50, 0)),
        "gated": ItemSpec("gated", TechCategory.BUILDING, Cost(10, 0), requires={"tech": 1}),
        "tech": ItemSpec("tech", TechCategory.RESEARCH, Cost(100, 0), requires={LAB: 1}),
        "tech2": ItemSpec("tech2", TechCategory.RESEARCH, Cost(10, 0)),
        "ship": ItemSpec("ship", TechCategory.SHIP, Cost(100, 50)),
    }
    return GameRules(FormulaConstants(), UniverseParams(), items)


def _step(sid, item, queue, target=1, after=()):
    return PathStep(sid, item, queue, target, after=tuple(after))


def _paths(research=(), **planets) -> PathSet:
    """planets: p1=[steps...] becomes planet 1's path."""
    built = {
        int(name[1:]): Path(f"planet-{name[1:]}", 1, tuple(steps))
        for name, steps in planets.items()
    }
    return PathSet(Path("research", 1, tuple(research)), built)


def _planet(metal=0.0, crystal=0.0, busy=(), **levels) -> PlanetView:
    return PlanetView(levels, Amounts(metal, crystal), frozenset(busy))


def _view(planets, research_busy=False, research_planet_id=1, research=None, **kw) -> WorldView:
    return WorldView(
        research or {}, planets, research_busy, research_planet_id, PlayerClass.GENERAL, **kw
    )


def _run(paths, view, progress=None):
    progress = progress or PathSetProgress()
    return next_jobs(_rules(), paths, progress, view)


def test_head_order_takes_stock_research_first_then_building_cannot_afford():
    paths = _paths([_step("r1", "tech", R)], p1=[_step("b1", "mine", B)])
    jobs = _run(paths, _view({1: _planet(150, **{LAB: 1})}))
    assert [j.item for j in jobs] == ["tech"]
    assert jobs[0].planet_id == 1 and jobs[0].cost == Amounts(100)


def test_custom_head_order_gives_the_stock_to_the_building():
    paths = _paths([_step("r1", "tech", R)], p1=[_step("b1", "mine", B)])
    view = _view({1: _planet(150, **{LAB: 1})}, head_order=(B, R, S))
    assert [j.item for j in _run(paths, view)] == ["mine"]


def test_surplus_never_pulls_the_next_step():
    steps = [_step("b1", "mine", B), _step("b2", "other", B)]
    jobs = _run(_paths(p1=steps), _view({1: _planet(10_000)}))
    assert [j.ref.step_id for j in jobs] == ["b1"]
    assert jobs[0].level_or_amount == 1


def test_unaffordable_head_does_not_let_a_cheaper_next_step_start():
    steps = [_step("b1", "mine", B), _step("b2", "other", B)]
    assert _run(_paths(p1=steps), _view({1: _planet(99)})) == ()


def test_building_job_is_the_next_level_with_its_cost():
    jobs = _run(_paths(p1=[_step("b1", "mine", B, 5)]), _view({1: _planet(1000, mine=2)}))
    assert jobs[0].level_or_amount == 3
    assert jobs[0].cost == Amounts(400)  # 100 * 2**2


def test_step_already_at_target_is_skipped_defensively():
    steps = [_step("b1", "mine", B, 2), _step("b2", "other", B)]
    jobs = _run(_paths(p1=steps), _view({1: _planet(1000, mine=2)}))
    assert [j.ref.step_id for j in jobs] == ["b2"]


def test_after_dependency_blocks_until_done():
    after = [StepRef("research", "r1")]
    paths = _paths([_step("r1", "tech2", R)], p1=[_step("b1", "mine", B, after=after)])
    view = _view({1: _planet(1000)}, research_busy=True)
    assert _run(paths, view) == ()
    done = PathSetProgress(done=frozenset(after))
    assert [j.item for j in _run(paths, view, done)] == ["mine"]


def test_requirement_blocks_and_met_requirement_starts():
    paths = _paths(p1=[_step("b1", "gated", B)])
    assert _run(paths, _view({1: _planet(100)})) == ()
    assert _run(paths, _view({1: _planet(100)}, research={"tech": 1}))[0].item == "gated"


def test_research_requirement_reads_lab_planet_not_other_planets():
    paths = _paths([_step("r1", "tech", R)])
    view = _view({1: _planet(500), 2: _planet(0, **{LAB: 1})}, research_planet_id=1)
    assert _run(paths, view) == ()


def test_lab_upgrade_conflicts_with_running_research_on_lab_planet_only():
    paths = _paths(p1=[_step("b1", LAB, B)], p2=[_step("b2", LAB, B)])
    view = _view({1: _planet(100), 2: _planet(100)}, research_busy=True)
    assert [j.planet_id for j in _run(paths, view)] == [2]


@pytest.mark.parametrize("item", [YARD, NANITE])
def test_shipyard_and_nanite_upgrade_conflict_with_busy_shipyard(item):
    paths = _paths(p1=[_step("b1", item, B)])
    assert _run(paths, _view({1: _planet(100, busy={S})})) == ()
    assert len(_run(paths, _view({1: _planet(100)}))) == 1


def test_shipyard_batch_is_min_of_remaining_and_affordable():
    paths = _paths(p1=[_step("s1", "ship", S, 10)])
    affordable = _run(paths, _view({1: _planet(350, 1000)}))[0]
    assert affordable.level_or_amount == 3 and affordable.cost == Amounts(300, 150)
    remaining = _run(
        paths,
        _view({1: _planet(10_000, 10_000)}),
        PathSetProgress(units_built={StepRef("planet-1", "s1"): 7}),
    )[0]
    assert remaining.level_or_amount == 3


def test_shipyard_batch_limited_by_scarcest_resource():
    paths = _paths(p1=[_step("s1", "ship", S, 10)])
    assert _run(paths, _view({1: _planet(1000, 120)}))[0].level_or_amount == 2


def test_shipyard_unaffordable_unit_is_a_resources_block_with_unit_cost():
    paths = _paths(p1=[_step("s1", "ship", S, 10)])
    view = _view({1: _planet(99, 1000)})
    assert _run(paths, view) == ()
    (blocked,) = blocked_heads(_rules(), paths, PathSetProgress(), view)
    assert blocked.wait is WaitReason.RESOURCES and blocked.cost == Amounts(100, 50)


def test_multi_planet_heads_are_taken_by_planet_id_and_share_nothing():
    paths = _paths(p2=[_step("b1", "other", B)], p1=[_step("b1", "other", B)])
    jobs = _run(paths, _view({2: _planet(100), 1: _planet(100)}))
    assert [j.planet_id for j in jobs] == [1, 2]


def test_building_and_shipyard_of_one_planet_both_start_when_affordable():
    paths = _paths(p1=[_step("b1", "other", B), _step("s1", "ship", S, 20)])
    jobs = _run(paths, _view({1: _planet(1000, 1000)}))
    assert [j.item for j in jobs] == ["other", "ship"]
    assert jobs[1].level_or_amount == 9  # the building left 900 metal; crystal allows 20
    assert jobs[1].cost == Amounts(900, 450)


def test_research_job_is_routed_and_paid_at_research_planet():
    paths = _paths([_step("r1", "tech2", R)])
    view = _view({1: _planet(0), 2: _planet(50)}, research_planet_id=2)
    (job,) = _run(paths, view)
    assert job.planet_id == 2
    left = view_after_start(view, job, R)
    assert left.planets[2].stock == Amounts(40) and left.research_busy
    assert left.planets[1].stock == Amounts(0)


def test_blocked_heads_report_reason_priority():
    after = [StepRef("research", "nope")]
    paths = _paths(
        p1=[_step("b1", "gated", B, after=after), _step("s1", "ship", S)],
        p2=[_step("b2", "gated", B), _step("s2", "ship", S)],
        p3=[_step("b3", LAB, B)],
    )
    view = _view(
        {
            1: _planet(1000, 1000, busy={B}),  # building: QUEUE beats DEPENDENCY and REQUIREMENTS
            2: _planet(0, 0),  # building: REQUIREMENTS beats RESOURCES; shipyard: RESOURCES
            3: _planet(1000),  # lab upgrade: CONFLICT
        },
        research_busy=True,
    )
    reasons = {
        (h.ref.path_id, h.ref.step_id): h.wait
        for h in blocked_heads(_rules(), paths, PathSetProgress(), view)
    }
    assert reasons[("planet-1", "b1")] is WaitReason.QUEUE
    assert reasons[("planet-2", "b2")] is WaitReason.REQUIREMENTS
    assert reasons[("planet-2", "s2")] is WaitReason.RESOURCES
    assert ("planet-1", "s1") not in reasons  # affordable: it starts, it is not blocked


def test_dependency_outranks_requirements():
    after = [StepRef("research", "r1")]
    paths = _paths([_step("r1", "tech2", R)], p1=[_step("b1", "gated", B, after=after)])
    view = _view({1: _planet(1000)}, research_busy=True)
    blocked = blocked_heads(_rules(), paths, PathSetProgress(), view)
    assert {h.ref.step_id: h.wait for h in blocked}["b1"] is WaitReason.DEPENDENCY


def test_conflict_outranks_resources():
    paths = _paths(p1=[_step("b1", LAB, B)])
    view = _view({1: _planet(0)}, research_busy=True)
    (blocked,) = blocked_heads(_rules(), paths, PathSetProgress(), view)
    assert blocked.wait is WaitReason.CONFLICT


def test_job_started_earlier_in_the_tick_creates_the_conflict_for_later_heads():
    paths = _paths([_step("r1", "tech2", R)], p1=[_step("b1", LAB, B)])
    jobs = _run(paths, _view({1: _planet(1000)}))
    assert [j.item for j in jobs] == ["tech2"]


def test_unknown_item_is_blocked_without_a_price_and_never_started():
    paths = _paths(p1=[_step("b1", "mystery", B)])
    view = _view({1: _planet(1000)})
    assert _run(paths, view) == ()
    (blocked,) = blocked_heads(_rules(), paths, PathSetProgress(), view)
    assert blocked.cost is None


def test_blocked_heads_leaves_out_the_steps_next_jobs_started():
    paths = _paths([_step("r1", "tech2", R)], p1=[_step("b1", "mine", B), _step("s1", "ship", S)])
    view = _view({1: _planet(200, 0)})
    jobs = _run(paths, view)
    assert [j.item for j in jobs] == ["tech2", "mine"]
    left = view
    for job in jobs:
        left = view_after_start(left, job, B if job.item == "mine" else R)
    started = frozenset(j.ref for j in jobs)
    assert {h.ref.step_id for h in blocked_heads(_rules(), paths, PathSetProgress(), left)} == {
        "r1",
        "b1",
        "s1",
    }
    after = blocked_heads(_rules(), paths, PathSetProgress(), left, started)
    assert [h.ref.step_id for h in after] == ["s1"]


@pytest.mark.parametrize("item", [YARD, NANITE])
def test_shipyard_job_does_not_start_beside_a_shipyard_upgrade_of_the_same_tick(item):
    paths = _paths(p1=[_step("b1", item, B), _step("s1", "ship", S)])
    assert [j.item for j in _run(paths, _view({1: _planet(1000, 1000)}))] == [item]


def test_shipyard_job_blocked_by_running_shipyard_upgrade_is_a_conflict():
    paths = _paths(p1=[_step("s1", "ship", S)])
    view = _view({1: PlanetView({}, Amounts(1000, 1000), frozenset({B}), YARD)})
    (blocked,) = blocked_heads(_rules(), paths, PathSetProgress(), view)
    assert blocked.wait is WaitReason.CONFLICT


def test_no_research_head_when_research_planet_is_missing_from_the_view():
    paths = _paths([_step("r1", "tech2", R)], p1=[_step("b1", "other", B)])
    view = _view({1: _planet(1000)}, research_planet_id=9)
    assert [j.item for j in _run(paths, view)] == ["other"]

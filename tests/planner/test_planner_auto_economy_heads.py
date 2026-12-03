"""economy_world: the building head, the stock and the heads that wait on resources."""

from ogame_bot.game.models import Cost, TechCategory
from ogame_bot.planner.auto.contracts import AutoConfig, AutoInputs, PlanetEconomy
from ogame_bot.planner.auto.economy_heads import economy_world
from ogame_bot.planner.dispatch_types import PlanetView, WorldView
from ogame_bot.planner.paths import Path, PathSet, PathSetProgress, PathStep, StepRef
from ogame_bot.planner.specs import (
    FormulaConstants,
    GameRules,
    ItemSpec,
    PlayerClass,
    UniverseParams,
)
from ogame_bot.planner.states import Amounts, QueuedJob, QueueKind
from ogame_bot.planner.timeline import WaitReason

B, R = QueueKind.BUILDING, QueueKind.RESEARCH
RULES = GameRules(
    FormulaConstants(),
    UniverseParams(),
    {
        "mine": ItemSpec("mine", TechCategory.BUILDING, Cost(1000, 0)),
        "cheap": ItemSpec("cheap", TechCategory.BUILDING, Cost(10, 0)),
        "tech": ItemSpec("tech", TechCategory.RESEARCH, Cost(0, 0, 500)),
        "other": ItemSpec("other", TechCategory.RESEARCH, Cost(0, 0, 800)),
    },
)
INCOME = Amounts(1, 1, 1)
MINE_PATH = (PathStep("m", "mine", B, 1),)
TECH_PATH = (PathStep("t", "tech", R, 1),)
BUILDING_REF = StepRef("planet-1", "m")
RESEARCH_REF = StepRef("research", "t")
NEXT_RESEARCH_REF = StepRef("research", "u")


def _world(
    stock,
    rate=INCOME,
    building=MINE_PATH,
    research=TECH_PATH,
    busy=frozenset(),
    research_planet=1,
    queued=(),
):
    paths = PathSet(Path("research", 1, tuple(research)), {1: Path("planet-1", 1, tuple(building))})
    planets = {1: PlanetView({}, stock, busy), 2: PlanetView({}, Amounts(), frozenset())}
    view = WorldView({}, planets, bool(queued), research_planet, PlayerClass.GENERAL)
    economy = PlanetEconomy(Amounts(1e6, 1e6, 1e6), rate, 0, 40)
    inputs = AutoInputs(
        AutoConfig(), paths, PathSetProgress(), view, tuple(queued), {1: economy, 2: economy}
    )
    return economy_world(RULES, inputs, 1)


def test_building_and_research_heads_waiting_on_resources():
    world = _world(Amounts(100, 0, 100))
    assert world.building_head.ref == BUILDING_REF
    assert world.building_head.wait is WaitReason.RESOURCES
    assert {h.ref: (h.cost, h.not_before) for h in world.heads} == {
        BUILDING_REF: (Amounts(1000, 0, 0), 0.0),
        RESEARCH_REF: (Amounts(0, 0, 500), 0.0),
    }
    assert world.stock == Amounts(100, 0, 100)


def test_none_when_the_building_queue_is_busy():
    assert _world(Amounts(100), busy=frozenset({B})) is None


def test_none_when_the_building_head_starts():
    assert _world(Amounts(5000)) is None


def test_stock_is_what_is_left_after_jobs_that_start_anyway():
    cheap = (PathStep("t", "other", R, 1),)
    world = _world(Amounts(100, 0, 900), research=cheap)
    # The 800-deuterium research starts this tick, so only 100 deuterium is left.
    assert world.stock == Amounts(100, 0, 100)
    assert [h.ref for h in world.heads] == [BUILDING_REF]


def test_research_of_another_planet_is_not_a_head():
    world = _world(Amounts(100, 0, 100), research_planet=2)
    assert [h.ref for h in world.heads] == [BUILDING_REF]


def test_busy_research_queue_gives_its_next_step_after_the_queue_frees():
    research = (PathStep("t", "tech", R, 1), PathStep("u", "other", R, 1))
    running = QueuedJob(R, 1, "tech", 1, 500.0)
    world = _world(Amounts(100, 0, 100), research=research, queued=[running])
    heads = {h.ref: h for h in world.heads}
    assert RESEARCH_REF not in heads
    assert heads[NEXT_RESEARCH_REF].not_before == 500.0
    assert heads[NEXT_RESEARCH_REF].cost == Amounts(0, 0, 800)


def test_none_when_a_needed_resource_has_no_income():
    assert _world(Amounts(100, 0, 100), rate=Amounts(1, 1, 0)) is None


def test_none_when_the_building_head_waits_for_something_else():
    building = (PathStep("m", "mine", B, 1, after=(StepRef("research", "t"),)),)
    assert _world(Amounts(100, 0, 100), building=building) is None


def test_research_that_starts_this_tick_holds_the_next_step_until_it_finishes():
    research = (PathStep("t", "other", R, 1), PathStep("u", "tech", R, 1))
    world = _world(Amounts(100, 0, 900), research=research)
    heads = {h.ref: h for h in world.heads}
    assert RESEARCH_REF not in heads
    assert heads[NEXT_RESEARCH_REF].not_before > 0
    assert heads[NEXT_RESEARCH_REF].cost == Amounts(0, 0, 500)

"""StorageFillRule: a nearly full store is upgraded only if it overflows before the next start."""

import pytest

from ogame_bot.game.models import Cost, TechCategory
from ogame_bot.planner.auto.contracts import (
    AutoConfig,
    AutoInputs,
    AutoReason,
    PlanetEconomy,
    StorageConfig,
)
from ogame_bot.planner.auto.storage_fill import StorageFillRule
from ogame_bot.planner.dispatch_types import PlanetView, WorldView
from ogame_bot.planner.paths import Path, PathSet, PathSetProgress, PathStep
from ogame_bot.planner.specs import (
    FormulaConstants,
    GameRules,
    ItemSpec,
    PlayerClass,
    ResourceKind,
    StorageSpec,
    UniverseParams,
)
from ogame_bot.planner.states import Amounts, QueuedJob, QueueKind

B = QueueKind.BUILDING
CAPACITY = 10000.0
RULES = GameRules(
    FormulaConstants(),
    UniverseParams(),
    {
        "mine": ItemSpec("mine", TechCategory.BUILDING, Cost(1000, 0)),
        "metalStorage": ItemSpec(
            "metalStorage",
            TechCategory.BUILDING,
            Cost(1000, 0),
            storage=StorageSpec(ResourceKind.METAL),
        ),
        "crystalStorage": ItemSpec(
            "crystalStorage",
            TechCategory.BUILDING,
            Cost(1000, 500),
            storage=StorageSpec(ResourceKind.CRYSTAL),
        ),
        "deuteriumTank": ItemSpec(
            "deuteriumTank",
            TechCategory.BUILDING,
            Cost(1000, 1000),
            storage=StorageSpec(ResourceKind.DEUTERIUM),
        ),
    },
)
CAPS = {ResourceKind.METAL: 3, ResourceKind.CRYSTAL: 3, ResourceKind.DEUTERIUM: 3}


def _run(stock, rate, levels=None, queued=(), caps=CAPS, with_path=True):
    """Run the rule on planet 1 whose path has one `mine` step costing 1000 metal."""
    steps = (PathStep("a", "mine", B, 1),) if with_path else ()
    paths = PathSet(Path("research", 1, ()), {1: Path("planet-1", 1, steps)})
    view = WorldView({}, {1: PlanetView(levels or {}, stock)}, False, 1, PlayerClass.GENERAL)
    economy = PlanetEconomy(Amounts(CAPACITY, CAPACITY, CAPACITY), rate, 0, 40)
    inputs = AutoInputs(AutoConfig(), paths, PathSetProgress(), view, tuple(queued), {1: economy})
    return StorageFillRule(StorageConfig(caps, 0.8), RULES)(inputs)


def test_fills_before_the_step_can_start():
    # 9000/10000 at 1/s fills in 1000 s; the 1000-metal step needs more metal than is left to wait.
    out = _run(Amounts(9000), Amounts(1), queued=[QueuedJob(B, 1, "x", 1, 5000.0)])
    (step,) = out.steps
    assert (step.planet_id, step.reason) == (1, AutoReason.STORAGE_FILLING)
    assert (step.step.item, step.step.target, step.step.queue) == ("metalStorage", 1, B)


def test_next_step_starting_sooner_emits_nothing():
    out = _run(Amounts(9000), Amounts(1), queued=[QueuedJob(B, 1, "x", 1, 10.0)])
    assert out.steps == ()


def test_target_level_follows_the_current_level():
    out = _run(Amounts(9000), Amounts(1), {"metalStorage": 2}, [QueuedJob(B, 1, "x", 1, 5000.0)])
    assert out.steps[0].step.target == 3


def test_below_fill_ratio_emits_nothing():
    assert _run(Amounts(5000), Amounts(1), queued=[QueuedJob(B, 1, "x", 1, 5000.0)]).steps == ()


def test_at_the_cap_emits_nothing():
    out = _run(Amounts(9000), Amounts(1), {"metalStorage": 3}, [QueuedJob(B, 1, "x", 1, 5000.0)])
    assert (out.steps, out.caps_reached) == ((), ())


def test_zero_rate_below_capacity_emits_nothing():
    assert _run(Amounts(9000), Amounts(0), queued=[QueuedJob(B, 1, "x", 1, 5000.0)]).steps == ()


def test_full_store_fires_even_with_zero_rate_when_nothing_is_affordable():
    # Stock is at capacity so income reads 0; the step costs crystal that is not there.
    paths = PathSet(
        Path("research", 1, ()), {1: Path("planet-1", 1, (PathStep("a", "crystalStorage", B, 1),))}
    )
    view = WorldView({}, {1: PlanetView({}, Amounts(CAPACITY))}, False, 1, PlayerClass.GENERAL)
    economy = PlanetEconomy(Amounts(CAPACITY, CAPACITY, CAPACITY), Amounts(), 0, 40)
    inputs = AutoInputs(AutoConfig(), paths, PathSetProgress(), view, (), {1: economy})
    out = StorageFillRule(StorageConfig(CAPS, 0.8), RULES)(inputs)
    assert [s.step.item for s in out.steps] == ["metalStorage"]


def test_full_store_with_an_affordable_idle_step_emits_nothing():
    assert _run(Amounts(CAPACITY), Amounts(0)).steps == ()


@pytest.mark.parametrize("with_path", [True, False])
def test_each_full_resource_gets_its_own_step(with_path):
    stock = Amounts(CAPACITY, 9000, 9000)
    out = _run(
        stock, Amounts(0, 1, 1), queued=[QueuedJob(B, 1, "x", 1, 5000.0)], with_path=with_path
    )
    assert {s.step.item for s in out.steps} == {"metalStorage", "crystalStorage", "deuteriumTank"}

"""StorageCostRule: storage upgrades for a step whose cost exceeds the planet's capacity."""

from ogame_bot.game.models import Cost, TechCategory
from ogame_bot.planner.auto.contracts import (
    AutoConfig,
    AutoInputs,
    AutoReason,
    PlanetEconomy,
    RuleOutput,
    StorageConfig,
)
from ogame_bot.planner.auto.storage_cost import StorageCostRule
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
from ogame_bot.planner.states import Amounts, QueueKind

B, R, S = QueueKind.BUILDING, QueueKind.RESEARCH, QueueKind.SHIPYARD
M, C, D = ResourceKind.METAL, ResourceKind.CRYSTAL, ResourceKind.DEUTERIUM
CAPACITY = Amounts(10_000, 10_000, 10_000)
ALL_CAPS = {M: 11, C: 9, D: 6}
NOTHING = RuleOutput()


def _store(key: str, resource: ResourceKind) -> ItemSpec:
    return ItemSpec(key, TechCategory.BUILDING, Cost(1000), storage=StorageSpec(resource))


def _rules() -> GameRules:
    items = {
        "big": ItemSpec("big", TechCategory.BUILDING, Cost(30_000, 0, 0)),
        "bigboth": ItemSpec("bigboth", TechCategory.BUILDING, Cost(30_000, 12_000, 0)),
        "small": ItemSpec("small", TechCategory.BUILDING, Cost(100, 0, 0)),
        "tech": ItemSpec("tech", TechCategory.RESEARCH, Cost(0, 30_000, 0)),
        "ship": ItemSpec("ship", TechCategory.SHIP, Cost(0, 0, 30_000)),
        "metalStorage": _store("metalStorage", M),
        "crystalStorage": _store("crystalStorage", C),
        "deutStorage": _store("deutStorage", D),
    }
    return GameRules(FormulaConstants(), UniverseParams(), items)


def _inputs(steps, stock=None, economies=None, planets=(1,)) -> AutoInputs:
    research = tuple(s for s in steps if s.queue is R)
    others = tuple(s for s in steps if s.queue is not R)
    paths = PathSet(Path("research", 1, research), {1: Path("planet-1", 1, others)})
    views = {p: PlanetView({}, stock or Amounts()) for p in planets}
    view = WorldView({}, views, False, 1, PlayerClass.GENERAL)
    if economies is None:
        economies = {1: PlanetEconomy(CAPACITY, Amounts(), 0, 30)}
    return AutoInputs(AutoConfig(), paths, PathSetProgress(), view, (), economies)


def _rule(caps=None) -> StorageCostRule:
    return StorageCostRule(StorageConfig(ALL_CAPS if caps is None else caps), _rules())


def _step(item, queue, target=1):
    return PathStep(f"s-{item}", item, queue, target)


def test_cost_over_capacity_adds_lowest_fitting_storage_step():
    out = _rule()(_inputs([_step("big", B)]))
    (auto,) = out.steps
    assert auto.reason is AutoReason.STORAGE_FOR_COST
    assert (auto.planet_id, auto.for_item, auto.for_level) == (1, "big", 1)
    assert auto.step.item == "metalStorage"
    assert auto.step.queue is B
    assert auto.step.target == 2
    assert auto.step.id == "auto.metalStorage.2"
    assert out.caps_reached == ()


def test_cost_within_capacity_adds_nothing():
    assert _rule()(_inputs([_step("small", B)])) == NOTHING


def test_stock_already_covering_cost_adds_nothing():
    assert _rule()(_inputs([_step("big", B)], stock=Amounts(metal=35_000))) == NOTHING


def test_need_above_cap_reports_cap_and_no_step():
    out = _rule({M: 1, C: 9, D: 6})(_inputs([_step("big", B)]))
    assert out.steps == ()
    (cap,) = out.caps_reached
    assert (cap.needed_level, cap.cap, cap.for_item) == (2, 1, "big")
    assert cap.storage_item == "metalStorage"


def test_two_resources_over_capacity_give_two_steps():
    out = _rule()(_inputs([_step("bigboth", B)]))
    assert {s.step.item for s in out.steps} == {"metalStorage", "crystalStorage"}


def test_planet_without_economy_adds_nothing():
    assert _rule()(_inputs([_step("big", B)], economies={})) == NOTHING


def test_zero_live_capacity_is_no_fit_not_a_crash():
    zero = {1: PlanetEconomy(Amounts(), Amounts(), 0, 30)}
    assert _rule()(_inputs([_step("big", B)], economies=zero)) == NOTHING


def test_research_is_paid_by_the_research_planet():
    economies = {
        1: PlanetEconomy(Amounts(10_000, 10_000, 10_000), Amounts(), 0, 30),
        2: PlanetEconomy(Amounts(10_000, 100_000, 10_000), Amounts(), 0, 30),
    }
    # The research planet (1) cannot hold the crystal; planet 2's roomy store is irrelevant.
    out = _rule()(_inputs([_step("tech", R)], economies=economies, planets=(1, 2)))
    (auto,) = out.steps
    assert (auto.planet_id, auto.step.item) == (1, "crystalStorage")


def test_shipyard_head_is_priced_per_unit():
    out = _rule()(_inputs([_step("ship", S, target=50)]))
    (auto,) = out.steps
    assert (auto.step.item, auto.for_item, auto.for_level) == ("deutStorage", "ship", None)

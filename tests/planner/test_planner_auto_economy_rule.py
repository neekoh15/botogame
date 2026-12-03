"""EconomyRule: pulls the next mine forward when no waiting head is delayed beyond the tolerance."""

from ogame_bot.game.models import Cost, TechCategory
from ogame_bot.planner.auto.contracts import (
    AutoConfig,
    AutoInputs,
    AutoReason,
    EconomyConfig,
    PlanetEconomy,
)
from ogame_bot.planner.auto.economy import EconomyRule
from ogame_bot.planner.dispatch_types import PlanetView, WorldView
from ogame_bot.planner.paths import Path, PathSet, PathSetProgress, PathStep, StepRef
from ogame_bot.planner.specs import (
    FormulaConstants,
    GameRules,
    ItemSpec,
    PlayerClass,
    ProductionSpec,
    ResourceKind,
    UniverseParams,
)
from ogame_bot.planner.states import Amounts, QueueKind

B, R = QueueKind.BUILDING, QueueKind.RESEARCH
# Metal and crystal income is high, deuterium scarce: the incident's shape (2.16 / 0.415 per s).
RATE = Amounts(2.16, 1.0, 0.415)
ENERGY = 1_000
# stock covers `big` metal and crystal but not its deuterium, as in the 2026-12-03 incident
INCIDENT_STOCK = Amounts(12_000, 6_000, 1_000)


def _mine(key: str, output: ResourceKind, cost: Cost) -> ItemSpec:
    production = ProductionSpec(output, 10, energy_use_base=20)
    return ItemSpec(key, TechCategory.BUILDING, cost, production=production)


def _rules() -> GameRules:
    items = {
        "metalMine": _mine("metalMine", ResourceKind.METAL, Cost(300, 100)),
        "crystalMine": _mine("crystalMine", ResourceKind.CRYSTAL, Cost(0, 100)),
        "deutMine": _mine("deutMine", ResourceKind.DEUTERIUM, Cost(300, 100)),
        "big": ItemSpec("big", TechCategory.BUILDING, Cost(10_000, 5_000, 4_000)),
        "tech": ItemSpec("tech", TechCategory.RESEARCH, Cost(0, 0, 2_000)),
    }
    return GameRules(FormulaConstants(), UniverseParams(), items)


def _inputs(path, stock, levels=None, energy=ENERGY, done=(), research=()) -> AutoInputs:
    paths = PathSet(Path("research", 1, tuple(research)), {1: Path("planet-1", 1, tuple(path))})
    planet = PlanetView(levels or {}, stock, frozenset(), None)
    view = WorldView({}, {1: planet}, False, 1, PlayerClass.GENERAL)
    economy = PlanetEconomy(Amounts(1e9, 1e9, 1e9), RATE, energy, 40)
    progress = PathSetProgress(done=frozenset(done))
    return AutoInputs(AutoConfig(), paths, progress, view, (), {1: economy})


def _run(path, stock, tolerance=0.0, **kwargs):
    rule = EconomyRule(EconomyConfig(True, tolerance), _rules())
    return rule(_inputs(path, stock, **kwargs)).steps


def _head():
    return PathStep("h", "big", B, 1)


def test_incident_deuterium_mine_is_proposed_and_shortens_both_waits():
    path = [_head(), PathStep("d", "deutMine", B, 8)]
    research = [PathStep("t", "tech", R, 1)]
    (auto,) = _run(path, INCIDENT_STOCK, levels={"deutMine": 7}, research=research)
    assert auto.reason is AutoReason.ECONOMY_PULL_FORWARD
    assert (auto.step.item, auto.step.target, auto.step.queue) == ("deutMine", 8, B)
    assert (auto.for_item, auto.for_level) == ("big", 1)
    assert auto.saved_seconds is not None and auto.saved_seconds > 0


def test_crystal_mine_that_delays_the_head_is_rejected_unless_tolerated():
    path = [_head(), PathStep("c", "crystalMine", B, 3)]
    stock = Amounts(12_000, 4_990, 4_000)  # only 10 crystal short: the head waits 10 s
    assert _run(path, stock, levels={"crystalMine": 2}) == ()
    (auto,) = _run(path, stock, tolerance=60, levels={"crystalMine": 2})
    assert auto.step.item == "crystalMine"


def test_the_mine_that_shortens_the_longest_wait_beats_an_earlier_one():
    path = [_head(), PathStep("m", "metalMine", B, 5), PathStep("d", "deutMine", B, 5)]
    (auto,) = _run(path, INCIDENT_STOCK, levels={"metalMine": 3, "deutMine": 3})
    assert auto.step.item == "deutMine"


def test_equal_waits_go_to_the_earlier_path_step():
    metal = PathStep("m", "metalMine", B, 5)
    crystal = PathStep("c", "crystalMine", B, 5)
    levels = {"metalMine": 3, "crystalMine": 3}
    assert _run([_head(), metal, crystal], INCIDENT_STOCK, levels=levels)[0].step.item == (
        "metalMine"
    )
    assert _run([_head(), crystal, metal], INCIDENT_STOCK, levels=levels)[0].step.item == (
        "crystalMine"
    )


def test_energy_balance_must_cover_the_mine():
    path = [_head(), PathStep("d", "deutMine", B, 8)]
    for energy in (-5, 0, 1):
        assert _run(path, INCIDENT_STOCK, levels={"deutMine": 7}, energy=energy) == ()
    assert _run(path, INCIDENT_STOCK, levels={"deutMine": 7}, energy=ENERGY)


def test_a_step_at_its_target_is_skipped_for_the_next_one():
    path = [_head(), PathStep("a", "deutMine", B, 3), PathStep("b", "deutMine", B, 6)]
    (auto,) = _run(path, INCIDENT_STOCK, levels={"deutMine": 3})
    assert auto.step.target == 4


def test_a_step_whose_after_is_not_done_blocks_its_item():
    gated = PathStep("a", "deutMine", B, 5, after=(StepRef("research", "x"),))
    path = [_head(), gated, PathStep("b", "deutMine", B, 9)]
    assert _run(path, INCIDENT_STOCK, levels={"deutMine": 3}) == ()
    done = (StepRef("research", "x"),)
    assert _run(path, INCIDENT_STOCK, levels={"deutMine": 3}, done=done)


def test_off_when_disabled_or_the_head_starts():
    path = [_head(), PathStep("d", "deutMine", B, 8)]
    off = EconomyRule(EconomyConfig(False), _rules())
    assert off(_inputs(path, INCIDENT_STOCK, levels={"deutMine": 7})).steps == ()
    assert _run(path, Amounts(50_000, 50_000, 50_000), levels={"deutMine": 7}) == ()


def test_a_mine_that_leaves_the_binding_resource_alone_is_free_at_tolerance_zero():
    path = [_head(), PathStep("m", "metalMine", B, 5)]
    for deuterium in range(500, 3_500, 137):  # the head waits on deuterium, which metal ignores
        stock = Amounts(12_000, 6_000, deuterium)
        assert _run(path, stock, levels={"metalMine": 3}), deuterium


def test_a_mine_that_spends_the_deuterium_a_head_can_never_replace_is_rejected():
    deut_mine = _mine("deutMine", ResourceKind.DEUTERIUM, Cost(300, 100, 500))
    items = {**_rules().items, "deutMine": deut_mine}
    rules = GameRules(FormulaConstants(), UniverseParams(), items)
    stock = Amounts(1_000, 6_000, 4_000)  # the head needs all the deuterium; none comes in
    inputs = _inputs([_head(), PathStep("d", "deutMine", B, 8)], stock, levels={"deutMine": 7})
    inputs.economies[1] = PlanetEconomy(Amounts(1e9, 1e9, 1e9), Amounts(2.16, 1.0, 0.0), ENERGY, 40)
    assert EconomyRule(EconomyConfig(True, 1e9), rules)(inputs).steps == ()


# --- solar plant candidate when energy is short ---

SOLAR = ProductionSpec(ResourceKind.ENERGY, 20)


def _solar_rules() -> GameRules:
    rules = _rules()
    items = {
        **rules.items,
        "solarPlant": ItemSpec(
            "solarPlant", TechCategory.BUILDING, Cost(100, 50), production=SOLAR
        ),
    }
    return GameRules(rules.constants, rules.universe, items)


def _run_solar(path, stock, tolerance=0.0, max_solar=25, **kwargs):
    rule = EconomyRule(EconomyConfig(True, tolerance, max_solar), _solar_rules())
    return rule(_inputs(path, stock, **kwargs)).steps


SOLAR_PATH = [_head(), PathStep("s", "solarPlant", B, 30)]


def test_negative_energy_proposes_the_next_solar_step():
    (auto,) = _run_solar(SOLAR_PATH, INCIDENT_STOCK, levels={"solarPlant": 5}, energy=-10)
    assert (auto.step.item, auto.step.target) == ("solarPlant", 6)
    assert auto.reason is AutoReason.ECONOMY_PULL_FORWARD
    assert (auto.for_item, auto.for_level) == ("big", 1)


def test_solar_is_not_considered_while_energy_is_enough():
    assert _run_solar(SOLAR_PATH, INCIDENT_STOCK, levels={"solarPlant": 5}, energy=0) == ()


def test_solar_is_considered_when_a_mine_was_left_out_for_energy():
    path = [*SOLAR_PATH, PathStep("d", "deutMine", B, 8)]
    levels = {"solarPlant": 5, "deutMine": 7}
    (auto,) = _run_solar(path, INCIDENT_STOCK, levels=levels, energy=1)
    assert auto.step.item == "solarPlant"


def test_solar_is_never_proposed_above_the_cap():
    path = [_head(), PathStep("s", "solarPlant", B, 30)]
    assert _run_solar(path, INCIDENT_STOCK, levels={"solarPlant": 25}, energy=-10) == ()
    assert _run_solar(path, INCIDENT_STOCK, levels={"solarPlant": 24}, energy=-10)
    assert _run_solar(path, INCIDENT_STOCK, levels={"solarPlant": 5}, max_solar=5, energy=-10) == ()


def test_solar_that_delays_a_head_beyond_the_tolerance_is_rejected():
    stock = Amounts(12_000, 4_990, 4_000)  # 10 crystal short for the head; solar costs 50 crystal
    levels = {"solarPlant": 5}
    assert _run_solar(SOLAR_PATH, stock, levels=levels, energy=-10) == ()
    assert _run_solar(SOLAR_PATH, stock, tolerance=600, levels=levels, energy=-10)

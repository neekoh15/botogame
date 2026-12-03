"""EnergyRule: satellites when the solar plant is capped and energy is, or will be, short."""

from ogame_bot.game.models import Cost, TechCategory
from ogame_bot.planner.auto.contracts import (
    AutoConfig,
    AutoInputs,
    AutoReason,
    EnergyConfig,
    PlanetEconomy,
)
from ogame_bot.planner.auto.energy import EnergyRule
from ogame_bot.planner.dispatch_types import PlanetView, WorldView
from ogame_bot.planner.paths import Path, PathSet, PathSetProgress, PathStep
from ogame_bot.planner.specs import (
    FormulaConstants,
    GameRules,
    ItemSpec,
    PlayerClass,
    ProductionSpec,
    ResourceKind,
    UniverseParams,
)
from ogame_bot.planner.states import Amounts, QueuedJob, QueueKind

B, S = QueueKind.BUILDING, QueueKind.SHIPYARD
PER_SAT = 30  # satellite energy at max temperature 40
MINE_L2_INCREASE = 13  # floor(10 * 2 * 1.1**2) - floor(10 * 1.1)


def _rules() -> GameRules:
    sat = ProductionSpec(ResourceKind.ENERGY, 1.0, 1.0, 140 / 6, 1 / 6)
    mine = ProductionSpec(ResourceKind.METAL, 30, energy_use_base=10)
    items = {
        "solarPlant": ItemSpec("solarPlant", TechCategory.BUILDING, Cost(10, 0)),
        "solarSatellite": ItemSpec(
            "solarSatellite", TechCategory.SHIP, Cost(0, 10), production=sat
        ),
        "mine": ItemSpec("mine", TechCategory.BUILDING, Cost(10, 0), factor=2.0, production=mine),
    }
    return GameRules(FormulaConstants(), UniverseParams(), items)


def _inputs(path_steps, levels=None, energy=0, queued=(), economy=True) -> AutoInputs:
    paths = PathSet(Path("research", 1), {1: Path("planet-1", 1, tuple(path_steps))})
    view = WorldView({}, {1: PlanetView(levels or {}, Amounts())}, False, 1, PlayerClass.GENERAL)
    economies = {1: PlanetEconomy(Amounts(), Amounts(), energy, 40)} if economy else {}
    return AutoInputs(AutoConfig(), paths, PathSetProgress(), view, tuple(queued), economies)


def _rule(enabled=True) -> EnergyRule:
    return EnergyRule(EnergyConfig(enabled), _rules())


def _solar(target):
    return PathStep("s", "solarPlant", B, target)


def test_below_solar_cap_emits_nothing():
    out = _rule()(_inputs([_solar(10)], {"solarPlant": 5}, energy=-100))
    assert out.steps == ()


def test_at_cap_with_deficit_orders_ceil_of_deficit_over_satellite_output():
    out = _rule()(_inputs([_solar(5)], {"solarPlant": 5}, energy=-61))
    (auto,) = out.steps
    assert auto.reason is AutoReason.ENERGY_DEFICIT
    assert (auto.planet_id, auto.step.item, auto.step.queue) == (1, "solarSatellite", S)
    assert auto.step.target == 3  # ceil(61 / PER_SAT)
    assert auto.for_item is None


def test_path_without_solar_steps_counts_as_capped():
    out = _rule()(_inputs([PathStep("m", "mine", B, 1)], {"mine": 1}, energy=-1))
    assert out.steps[0].step.target == 1


def test_positive_balance_that_the_next_mine_level_would_break():
    path = [PathStep("m", "mine", B, 5)]
    out = _rule()(_inputs(path, {"mine": 1}, energy=MINE_L2_INCREASE - 5))
    (auto,) = out.steps
    assert auto.step.target == 1
    assert (auto.for_item, auto.for_level) == ("mine", 2)


def test_positive_balance_that_covers_the_next_mine_level_emits_nothing():
    path = [PathStep("m", "mine", B, 5)]
    assert _rule()(_inputs(path, {"mine": 1}, energy=MINE_L2_INCREASE)).steps == ()


def test_same_need_gives_same_id_on_every_tick():
    inputs = _inputs([_solar(5)], {"solarPlant": 5}, energy=-45)
    assert _rule()(inputs).steps[0].step.id == _rule()(inputs).steps[0].step.id


def test_satellites_already_queued_count_as_energy():
    queued = [QueuedJob(S, 1, "solarSatellite", 2, 60.0)]
    inputs = _inputs([_solar(5)], {"solarPlant": 5}, energy=-61, queued=queued)
    assert _rule()(inputs).steps[0].step.target == 1  # ceil((61 - 2 * PER_SAT) / PER_SAT)


def test_disabled_emits_nothing():
    assert _rule(False)(_inputs([_solar(5)], {"solarPlant": 5}, energy=-100)).steps == ()


def test_no_economy_emits_nothing():
    inputs = _inputs([_solar(5)], {"solarPlant": 5}, economy=False)
    assert _rule()(inputs).steps == ()

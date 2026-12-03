"""Regression: the 2026-12-03 homeworld, energy at -19 with 15.6k metal idle, gets solar 14."""

from ogame_bot.planner.auto.contracts import (
    AutoConfig,
    AutoInputs,
    AutoReason,
    EconomyConfig,
    PlanetEconomy,
)
from ogame_bot.planner.auto.economy import EconomyRule
from ogame_bot.planner.dispatch_types import PlanetView, WorldView
from ogame_bot.planner.files.formulas_file import DEFAULT_FORMULAS_PATH, load_rules
from ogame_bot.planner.paths import Path, PathSet, PathSetProgress, PathStep
from ogame_bot.planner.specs import PlayerClass, UniverseParams
from ogame_bot.planner.states import Amounts, QueuedJob, QueueKind

SPEED_PER_SECOND = 8 / 3600
FACTOR = 896 / 915  # solar 13 produces 896 against the 915 the mines use
LEVELS = {
    "solarPlant": 13,
    "metalMine": 11,
    "crystalMine": 10,
    "deuteriumSynthesizer": 8,
    "shipyard": 6,
    "combustionDrive": 5,
    "roboticsFactory": 8,
}


def test_solar_14_is_proposed_for_the_shipyard_head_without_delaying_the_research_head():
    rules = load_rules(DEFAULT_FORMULAS_PATH, UniverseParams(economy_speed=8, research_speed=8))
    rate = Amounts(
        (30 + 30 * 11 * 1.1**11 * FACTOR) * SPEED_PER_SECOND,
        (15 + 20 * 10 * 1.1**10 * FACTOR) * SPEED_PER_SECOND,
        10 * 8 * 1.1**8 * FACTOR * 1.12 * SPEED_PER_SECOND,
    )
    steps = (PathStep("h", "shipyard", QueueKind.BUILDING, 7),)
    solar = PathStep("s", "solarPlant", QueueKind.BUILDING, 25)
    research = Path("research", 1, (PathStep("r", "combustionDrive", QueueKind.RESEARCH, 6),))
    paths = PathSet(research, {1: Path("planet-1", 1, (*steps, solar))})
    planet = PlanetView(LEVELS, Amounts(15_600, 43_000, 276), frozenset(), None)
    view = WorldView({}, {1: planet}, False, 1, PlayerClass.GENERAL)
    busy = (QueuedJob(QueueKind.RESEARCH, 1, "energyTechnology", 3, 3600.0),)
    economy = PlanetEconomy(Amounts(1e9, 1e9, 1e9), rate, -19, 40)
    inputs = AutoInputs(AutoConfig(), paths, PathSetProgress(), view, busy, {1: economy})

    (auto,) = EconomyRule(EconomyConfig(), rules)(inputs).steps

    assert (auto.step.item, auto.step.target) == ("solarPlant", 14)
    assert auto.reason is AutoReason.ECONOMY_PULL_FORWARD
    assert (auto.for_item, auto.for_level) == ("shipyard", 7)
    assert auto.saved_seconds is not None and auto.saved_seconds > 0

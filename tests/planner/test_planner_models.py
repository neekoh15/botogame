import pytest

from ogame_bot.game.models import Cost, TechCategory
from ogame_bot.planner.contracts import (
    Amounts,
    FormulaConstants,
    GameRules,
    ItemSpec,
    Path,
    PathError,
    PathSet,
    PathStep,
    PlanetParams,
    QueueKind,
    StepRef,
    UniverseParams,
    UnknownItemError,
    parse_ref,
    queue_of,
)


def test_amounts_arithmetic_and_covers():
    a = Amounts(10, 20, 30)
    assert a - Amounts(10, 25, 0) == Amounts(0, -5, 30)
    assert a.covers(Amounts(10, 20, 30))
    assert a.covers(Amounts(10, 20, 30 + 1e-9))
    assert not a.covers(Amounts(10, 21, 0))


def test_amounts_of_drops_energy():
    assert Amounts.of(Cost(1, 2, 3, energy=9)) == Amounts(1.0, 2.0, 3.0)


def test_levels_for_merges_research_with_that_planets_holdings(make_planet, make_snapshot):
    p1 = make_planet(1, buildings={"metalMine": 5}, units={"smallCargo": 2})
    p2 = make_planet(2, buildings={"metalMine": 9})
    snap = make_snapshot([p1, p2], research={"energyTechnology": 3})
    assert snap.levels_for(1) == {"energyTechnology": 3, "metalMine": 5, "smallCargo": 2}
    assert snap.levels_for(2) == {"energyTechnology": 3, "metalMine": 9}


def test_levels_of_planet_key_wins_over_account(make_planet):
    from ogame_bot.planner.contracts import AccountState, PlayerClass, levels_of

    account = AccountState(PlayerClass.GENERAL, {"x": 1})
    assert levels_of(account, make_planet(1, buildings={"x": 2})) == {"x": 2}


def test_snapshot_rejects_research_planet_outside_planets(make_planet, make_snapshot):
    with pytest.raises(ValueError):
        make_snapshot([make_planet(1)], research_planet_id=99)


def test_snapshot_rejects_duplicate_planet_ids(make_planet, make_snapshot):
    with pytest.raises(ValueError):
        make_snapshot([make_planet(1), make_planet(1)])


def test_parse_ref_bare_uses_home_path():
    assert parse_ref("b004", "research") == StepRef("research", "b004")


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("planet-7:b1", StepRef("planet-7", "b1")),
        ("research:r7", StepRef("research", "r7")),
    ],
)
def test_parse_ref_qualified(text, expected):
    assert parse_ref(text, "planet-1") == expected


@pytest.mark.parametrize(
    "text", ["", ":b1", "research:", "a:b:c", "moon-1:b1", "b 1", "planet-x:b1"]
)
def test_parse_ref_malformed_raises(text):
    with pytest.raises(PathError):
        parse_ref(text, "research")


def _step(step_id: str, target: int = 1) -> PathStep:
    return PathStep(step_id, "metalMine", QueueKind.BUILDING, target)


def test_path_rejects_duplicate_step_ids():
    with pytest.raises(PathError):
        Path("planet-1", 1, (_step("b1"), _step("b1", 2)))


def test_path_scope_properties_and_validation():
    assert Path("planet-7", 1).planet_id == 7
    assert Path("planet-7", 1).kind == "planet"
    assert Path("research", 1).planet_id is None
    for bad in ("moon-7", "planet-07", "planet-"):
        with pytest.raises(PathError):
            Path(bad, 1)


@pytest.mark.parametrize(("step_id", "target"), [("", 1), ("b 1", 1), ("b1", 0)])
def test_path_step_rejects_bad_id_and_low_target(step_id, target):
    with pytest.raises(PathError):
        _step(step_id, target)


def test_pathset_get_and_step():
    research = Path("research", 1, (PathStep("r1", "energyTechnology", QueueKind.RESEARCH, 1),))
    planet = Path("planet-7", 1, (_step("b1"),))
    paths = PathSet(research, {7: planet})
    assert paths.get("planet-7") is planet
    assert paths.step(StepRef("research", "r1")).item == "energyTechnology"
    with pytest.raises(PathError):
        paths.get("planet-8")
    with pytest.raises(PathError):
        paths.step(StepRef("planet-7", "nope"))


def test_pathset_rejects_planet_path_under_wrong_key():
    with pytest.raises(PathError):
        PathSet(Path("research", 1), {7: Path("planet-8", 1)})


def test_queue_of_maps_every_category():
    assert {queue_of(c) for c in TechCategory} == set(QueueKind)
    assert queue_of(TechCategory.DEFENSE) is QueueKind.SHIPYARD


def test_queue_of_unknown_category_raises():
    with pytest.raises(ValueError):
        queue_of("moon")  # type: ignore[arg-type]


def test_rules_spec_unknown_item_raises():
    spec = ItemSpec("metalMine", TechCategory.BUILDING, Cost(60, 15))
    rules = GameRules(FormulaConstants(), UniverseParams(), {"metalMine": spec})
    assert rules.spec("metalMine") is spec
    with pytest.raises(UnknownItemError):
        rules.spec("deathStar")


@pytest.mark.parametrize("position", [0, 16])
def test_planet_params_position_out_of_range_raises(position):
    with pytest.raises(ValueError):
        PlanetParams(position=position, max_temperature=0)

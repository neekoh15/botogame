import json
from pathlib import Path

import pytest

from ogame_bot.game.models import Cost, TechCategory
from ogame_bot.planner.contracts import (
    Amounts,
    DataFileError,
    FormulaConstants,
    GameRules,
    ItemSpec,
    RequirementCycleError,
    RoundMode,
    UniverseParams,
    UnknownItemError,
)
from ogame_bot.planner.files.formulas_file import DEFAULT_FORMULAS_PATH, load_rules, parse_rules
from ogame_bot.planner.formulas.costs import cost_at, units_cost
from ogame_bot.planner.formulas.requirements import check_acyclic, missing_requirements

CATALOG = Path(__file__).resolve().parents[2] / "ogame_bot" / "game" / "data" / "catalog.json"
RULE_CATEGORIES = {"building", "research", "ship", "defense"}


def _spec(key="x", cost=(100, 50, 0), factor=1.5, **kw) -> ItemSpec:
    return ItemSpec(key, TechCategory.BUILDING, Cost(*cost), factor=factor, **kw)


def _rules(**specs: ItemSpec) -> GameRules:
    return GameRules(FormulaConstants(), UniverseParams(), specs)


def _item(requires: dict[str, int] | None = None) -> ItemSpec:
    return _spec(requires=requires or {})


@pytest.fixture(scope="module")
def shipped() -> GameRules:
    return load_rules(DEFAULT_FORMULAS_PATH, UniverseParams())


def test_cost_floor_mode_floors_each_component_and_level_one_is_base():
    spec = _spec(cost=(60, 15, 0), factor=1.5)
    assert cost_at(spec, 1) == Amounts(60, 15, 0)
    assert cost_at(spec, 3) == Amounts(135, 33, 0)  # 33.75 floored


def test_cost_nearest_mode_rounds_to_multiple_with_ties_up():
    spec = _spec(cost=(4000, 8000, 4000), factor=1.75, round_to=100, round_mode=RoundMode.NEAREST)
    assert cost_at(spec, 2) == Amounts(7000, 14000, 7000)
    assert cost_at(spec, 3) == Amounts(12300, 24500, 12300)  # 12250 ties up, 24500, 12250
    tie = _spec(cost=(250, 0, 0), factor=1.0, round_to=100, round_mode=RoundMode.NEAREST)
    assert cost_at(tie, 1).metal == 300


def test_cost_floor_with_round_to_multiple():
    spec = _spec(cost=(1990, 0, 0), factor=1.0, round_to=100)
    assert cost_at(spec, 1).metal == 1900


def test_cost_rejects_level_below_one():
    with pytest.raises(ValueError):
        cost_at(_spec(), 0)


def test_units_cost_multiplies_unit_cost_and_ignores_level():
    unit = _spec(cost=(2000, 2000, 500), factor=1.0)
    assert units_cost(unit, 3) == Amounts(6000, 6000, 1500)
    with pytest.raises(ValueError):
        units_cost(unit, 0)


def test_missing_requirements_reports_unmet_direct_ones_and_absent_key_is_zero():
    rules = _rules(
        a=_item(),
        b=_item(),
        c=_item({"a": 3, "b": 1}),
    )
    assert missing_requirements(rules, "c", {"a": 3}) == {"b": 1}
    assert missing_requirements(rules, "c", {"a": 2, "b": 5}) == {"a": 3}
    assert missing_requirements(rules, "c", {}) == {"a": 3, "b": 1}
    assert missing_requirements(rules, "c", {"a": 3, "b": 1}) == {}
    with pytest.raises(UnknownItemError):
        missing_requirements(rules, "nope", {})


def test_check_acyclic_detects_a_cycle_and_accepts_a_dag():
    check_acyclic(_rules(a=_item(), b=_item({"a": 1}), c=_item({"a": 1, "b": 2})))
    cyclic = _rules(a=_item({"c": 1}), b=_item({"a": 1}), c=_item({"b": 1}))
    with pytest.raises(RequirementCycleError):
        check_acyclic(cyclic)


def test_check_acyclic_rejects_unknown_requires_key():
    with pytest.raises(UnknownItemError):
        check_acyclic(_rules(a=_item({"ghost": 1})))


MINIMAL = """
[items.a]
category = "building"
cost = { metal = 10 }
factor = 2.0
"""


def test_parse_rules_reads_items_and_constants():
    text = (
        "[constants]\nstorage_base = 7000\n[constants.position_bonus.metal]\n8 = 0.35\n" + MINIMAL
    )
    rules = parse_rules(text, UniverseParams())
    assert rules.constants.storage_base == 7000
    assert next(iter(rules.constants.position_bonus.values())) == {8: 0.35}
    assert cost_at(rules.spec("a"), 2).metal == 20


@pytest.mark.parametrize(
    "text",
    [
        MINIMAL + "bogus = 1\n",
        MINIMAL + "requires = { ghost = 1 }\n",
        MINIMAL + 'round_mode = "ceil"\n',
        MINIMAL + '[items.a.production]\noutput = "gold"\nbase = 1.0\n',
        "[constants]\nnot_a_constant = 1\n" + MINIMAL,
        "not = [valid",
    ],
)
def test_parse_rules_rejects_bad_files(text):
    with pytest.raises(DataFileError):
        parse_rules(text, UniverseParams())


def test_load_rules_missing_file_is_a_data_file_error(tmp_path):
    with pytest.raises(DataFileError):
        load_rules(tmp_path / "absent.toml", UniverseParams())


def test_shipped_rules_are_acyclic(shipped):
    check_acyclic(shipped)


def test_shipped_rules_cover_every_catalog_item_of_the_rule_categories(shipped):
    catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
    expected = {i["key"] for i in catalog if i["category"] in RULE_CATEGORIES}
    assert expected <= set(shipped.items)
    for key in expected:
        assert shipped.spec(key).category.value in RULE_CATEGORIES


def test_astrophysics_path_depends_on_espionage_and_impulse(shipped):
    needs = missing_requirements(shipped, "astrophysicsTechnology", {"researchLaboratory": 3})
    assert needs == {"espionageTechnology": 4, "impulseDriveTechnology": 3}

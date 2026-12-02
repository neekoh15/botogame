"""Item objects: costs, requirements, durations and actions through the port."""

import asyncio

import pytest

from ogame_bot.domain import items as items_module
from ogame_bot.domain.items import Building, Research, ShipType
from ogame_bot.domain.ports import ItemContext
from ogame_bot.planner.contracts import Amounts, PlayerClass


def _make(kind, key, rules, techs, port, levels=None, player_class=PlayerClass.GENERAL):
    ctx = ItemContext(rules, lambda: dict(levels or {}), port, player_class)
    return kind(key, techs[key], rules.spec(key), ctx)


@pytest.fixture
def port(fake_port, techs):
    fake_port.techs = dict(techs)
    fake_port.levels = {"metalMine": 4}
    return fake_port


def test_leveled_costs_price_the_next_level(rules, techs, port):
    mine = _make(Building, "metalMine", rules, techs, port)
    mine.record(1)
    assert mine.next_cost() == Amounts(90.0, 22.0)  # level 2: 60*1.5, 15*1.5 floored
    assert mine.cost(1) == Amounts(60.0, 15.0)


def test_unit_costs_scale_with_the_amount(rules, techs, port):
    ship = _make(ShipType, "fighterLight", rules, techs, port)
    assert ship.next_cost() == Amounts(3000.0, 1000.0)
    assert ship.cost(4) == Amounts(12000.0, 4000.0)


def test_missing_requirements_name_what_is_short(rules, techs, port):
    levels = {"researchLaboratory": 1, "energyTechnology": 1}
    laser = _make(Research, "laserTechnology", rules, techs, port, levels)
    assert laser.missing_requirements() == {"energyTechnology": 2}
    assert not laser.requirements_met()


def test_requirements_met_when_every_level_is_reached(rules, techs, port):
    levels = {"researchLaboratory": 1, "energyTechnology": 2}
    assert _make(Research, "laserTechnology", rules, techs, port, levels).requirements_met()


def test_duration_uses_the_next_level_and_the_context(rules, techs, port, monkeypatch):
    seen = {}

    def fake_duration(rules_, item, n, context):
        seen.update(item=item, n=n, levels=dict(context.levels), cls=context.player_class)
        return 42.0

    monkeypatch.setattr(items_module, "duration_seconds", fake_duration)
    levels = {"roboticsFactory": 3}
    mine = _make(Building, "metalMine", rules, techs, port, levels, PlayerClass.DISCOVERER)
    mine.record(5)
    assert mine.next_duration() == 42.0
    assert seen == {
        "item": "metalMine",
        "n": 6,
        "levels": levels,
        "cls": PlayerClass.DISCOVERER,
    }


def test_upgrade_goes_through_the_port_and_keeps_the_level(rules, techs, port):
    mine = _make(Building, "metalMine", rules, techs, port)
    mine.record(4)
    result = asyncio.run(mine.upgrade())
    assert result.ok
    assert port.calls == [("build_building", "metalMine", 1)]
    assert mine.level == 4


def test_research_upgrade_uses_the_research_call(rules, techs, port):
    asyncio.run(_make(Research, "energyTechnology", rules, techs, port).upgrade())
    assert port.calls == [("research", "energyTechnology", 1)]


def test_build_passes_the_batch_and_keeps_the_amount(rules, techs, port):
    ship = _make(ShipType, "fighterLight", rules, techs, port)
    asyncio.run(ship.build(7))
    assert port.calls == [("build_units", "fighterLight", 7)]
    assert ship.amount == 0


def test_refused_action_is_returned_not_raised(rules, techs, port):
    port.refuse = True
    result = asyncio.run(_make(Building, "metalMine", rules, techs, port).upgrade())
    assert not result.ok


def test_observe_reads_the_level_from_the_port(rules, techs, port):
    mine = _make(Building, "metalMine", rules, techs, port)
    asyncio.run(mine.observe())
    assert mine.level == 4


def test_building_duration_follows_the_robotics_level(rules, techs, port):
    plain = _make(Building, "metalMine", rules, techs, port)
    boosted = _make(Building, "metalMine", rules, techs, port, {"roboticsFactory": 3})
    assert plain.duration(1) == 108.0  # floor(3600 * 75 / 2500)
    assert boosted.duration(1) == 27.0  # the same job at robotics 3: / (1 + 3)


def test_observe_of_an_unlisted_item_raises(rules, techs, fake_port):
    mine = _make(Building, "metalMine", rules, techs, fake_port)
    with pytest.raises(LookupError):
        asyncio.run(mine.observe())

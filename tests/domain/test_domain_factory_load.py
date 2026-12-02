"""load_account: the real s279-en data loads; an unknown step item is rejected."""

from pathlib import Path

import pytest

from ogame_bot.domain.factory import AccountWiring, load_account
from ogame_bot.domain.income import NullIncome
from ogame_bot.game.contracts import Coords
from ogame_bot.planner.errors import PathError

REAL_MANIFEST = Path(__file__).parents[2] / "paths" / "s279-en" / "account.toml"
MANIFEST = """
player_class = "discoverer"
research_planet_id = 7
research_path_file = "research.toml"

[[planet]]
id = 7
coords = "2:77:11"
max_temperature = 17
path_file = "planet-7.toml"
"""
RESEARCH = '[path]\nscope = "research"\nversion = 1\n'
PLANET = '[path]\nscope = "planet-7"\nversion = 1\n'
BAD_STEP = '\n[[step]]\nid = "x1"\nitem = "notAnItem"\nqueue = "building"\ntarget = 2\n'


def _wiring(catalog, real_rules) -> AccountWiring:
    return AccountWiring(real_rules, catalog, lambda planet_id: object(), NullIncome())


def test_loads_the_real_s279_paths(catalog, real_rules):
    account = load_account(REAL_MANIFEST, _wiring(catalog, real_rules))
    planet = account.planet(33681958)
    assert planet.coords == Coords(2, 77, 11)
    assert planet.params.position == 11
    assert account.research_path is not None and account.research_path.steps
    assert planet.path is not None and planet.path.steps
    assert "metalMine" in planet.buildings and "energyTechnology" in account.research
    assert account.path_set().planets[33681958] is planet.path


def test_unknown_step_item_is_rejected(tmp_path, catalog, real_rules):
    (tmp_path / "account.toml").write_text(MANIFEST, encoding="utf-8")
    (tmp_path / "research.toml").write_text(RESEARCH, encoding="utf-8")
    (tmp_path / "planet-7.toml").write_text(PLANET + BAD_STEP, encoding="utf-8")
    with pytest.raises(PathError, match="notAnItem"):
        load_account(tmp_path / "account.toml", _wiring(catalog, real_rules))

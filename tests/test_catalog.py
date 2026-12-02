import json
from pathlib import Path

import pytest

from ogame_bot.game.catalog import load_catalog
from ogame_bot.game.contracts import TechCategory, UnknownTechError


@pytest.fixture(scope="module")
def catalog():
    return load_catalog()


def _entry(tech_id: int, key: str, **extra) -> dict:
    return {
        "id": tech_id, "key": key, "name": f"Name {key}", "name_es": f"Nombre {key}",
        "aliases": [], "category": "ship", "page": "shipyard", **extra,
    }  # fmt: skip


def _write(tmp_path: Path, entries: list[dict]) -> Path:
    path = tmp_path / "catalog.json"
    path.write_text(json.dumps(entries), encoding="utf-8")
    return path


@pytest.mark.parametrize(
    "ref",
    [204, "204", " 204 ", "fighterLight", "FIGHTERLIGHT", "Light Fighter", "light_fighter",
     "Cazador ligero", "cazador-ligero", "CAZADOR  LIGERO"],
)  # fmt: skip
def test_resolve_finds_same_tech_through_every_form(catalog, ref):
    assert catalog.resolve(ref).id == 204


def test_resolve_ignores_accents(catalog):
    assert catalog.resolve("satelite solar").id == 212
    assert catalog.resolve("Satélite solar").id == 212
    assert catalog.resolve("Escudo PLANETARIO").id == 11112


def test_unknown_name_lists_close_matches(catalog):
    with pytest.raises(UnknownTechError, match="Light Fighter"):
        catalog.resolve("light fiter")


def test_unknown_id_and_gibberish_raise(catalog):
    with pytest.raises(UnknownTechError):
        catalog.resolve(999999)
    with pytest.raises(UnknownTechError):
        catalog.resolve("zzzzqqqq")


def test_by_category_places_satellite_and_crawler_under_ship(catalog):
    ships = {tech.id for tech in catalog.by_category(TechCategory.SHIP)}
    buildings = {tech.id for tech in catalog.by_category(TechCategory.BUILDING)}
    assert {212, 217} <= ships
    assert not {212, 217} & buildings
    assert 1 in buildings


def test_categories_partition_the_catalog(catalog):
    total = sum(len(catalog.by_category(category)) for category in TechCategory)
    assert total == len(catalog.all())


def test_alias_shared_by_two_techs_is_rejected_at_load(tmp_path):
    path = _write(
        tmp_path, [_entry(1, "a", aliases=["Cazador"]), _entry(2, "b", aliases=["cazador"])]
    )
    with pytest.raises(ValueError, match="matches both"):
        load_catalog(path)


def test_duplicate_id_and_unknown_category_are_rejected(tmp_path):
    with pytest.raises(ValueError, match="duplicate"):
        load_catalog(_write(tmp_path, [_entry(1, "a"), _entry(1, "b")]))
    with pytest.raises(ValueError, match="malformed"):
        load_catalog(_write(tmp_path, [_entry(1, "a", category="nope")]))

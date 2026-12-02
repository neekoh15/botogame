"""Technology catalog: loads the bundled data file and resolves ids, keys and names to a Tech."""

from pathlib import Path

from ogame_bot.game.contracts import Catalog

CATALOG_PATH = Path(__file__).parent / "data" / "catalog.json"
"""Bundled JSON data file (72 techs: id, css key, English and Spanish names, aliases, category,
page). Created by the catalog task."""


def load_catalog(path: Path = CATALOG_PATH) -> Catalog:
    """Read the data file and return a Catalog.

    The returned object implements `resolve` (id, css key, English or Spanish name or alias;
    case- and accent-insensitive; raises `UnknownTechError` listing close matches),
    `by_category` and `all`. Raises `FileNotFoundError` if the data file is missing and
    `ValueError` if it is malformed (duplicate ids, unknown category).
    """
    raise NotImplementedError

"""Spanish display names of the catalog items."""

import json
from collections.abc import Callable
from pathlib import Path

from ogame_bot.game.catalog import CATALOG_PATH

NameOf = Callable[[str], str]


def spanish_names(path: Path = CATALOG_PATH) -> NameOf:
    """Maps an item key to its Spanish name from the catalog file; an unknown key maps to
    itself."""
    entries = json.loads(path.read_text(encoding="utf-8"))
    names = {entry["key"]: entry["name_es"] for entry in entries}
    return lambda key: names.get(key, key)

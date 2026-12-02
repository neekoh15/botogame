"""Technology catalog: loads the bundled data file and resolves ids, keys and names to a Tech."""

import difflib
import json
import re
import unicodedata
from pathlib import Path
from typing import Any

from ogame_bot.game.contracts import Catalog, Tech, TechCategory, TechId, UnknownTechError

CATALOG_PATH = Path(__file__).parent / "data" / "catalog.json"
"""Bundled JSON data file (72 techs: id, css key, English and Spanish names, aliases, category,
page)."""

_SEPARATORS = re.compile(r"[\s_\-]+")
_MAX_SUGGESTIONS = 5
_SUGGESTION_CUTOFF = 0.6


def _normalize(text: str) -> str:
    """Case-, accent- and separator-insensitive form used for every lookup."""
    decomposed = unicodedata.normalize("NFKD", text.strip())
    plain = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return _SEPARATORS.sub("", plain.casefold())


class _TechCatalog:
    """In-memory catalog: techs in file order plus a normalized-name index."""

    def __init__(self, techs: list[Tech], names: dict[TechId, list[str]]) -> None:
        self._techs = techs
        self._by_id = {tech.id: tech for tech in techs}
        self._index = self._build_index(names)

    def _build_index(self, names: dict[TechId, list[str]]) -> dict[str, Tech]:
        index: dict[str, Tech] = {}
        for tech in self._techs:
            for name in names[tech.id]:
                key = _normalize(name)
                owner = index.setdefault(key, tech)
                if owner is not tech:
                    raise ValueError(
                        f"alias {name!r} matches both tech {owner.id} and tech {tech.id}"
                    )
        return index

    def resolve(self, ref: str | int) -> Tech:
        """See `Catalog.resolve`."""
        if isinstance(ref, int):
            return self._resolve_id(ref, ref)
        key = _normalize(ref)
        if key.isdecimal():
            return self._resolve_id(int(key), ref)
        tech = self._index.get(key)
        if tech is None:
            raise UnknownTechError(self._unknown_message(ref, key))
        return tech

    def by_category(self, category: TechCategory) -> list[Tech]:
        """See `Catalog.by_category`."""
        return [tech for tech in self._techs if tech.category is category]

    def all(self) -> list[Tech]:
        """See `Catalog.all`."""
        return list(self._techs)

    def _resolve_id(self, tech_id: TechId, ref: str | int) -> Tech:
        tech = self._by_id.get(tech_id)
        if tech is None:
            raise UnknownTechError(f"unknown technology id {ref!r}")
        return tech

    def _unknown_message(self, ref: str | int, key: str) -> str:
        close = difflib.get_close_matches(
            key, list(self._index), n=_MAX_SUGGESTIONS, cutoff=_SUGGESTION_CUTOFF
        )
        suggestions = list(
            dict.fromkeys(f"{self._index[k].name} ({self._index[k].id})" for k in close)
        )
        message = f"unknown technology {ref!r}"
        if suggestions:
            message += "; did you mean: " + ", ".join(suggestions)
        return message


def _parse_entry(entry: dict[str, Any]) -> tuple[Tech, list[str]]:
    try:
        tech = Tech(
            id=int(entry["id"]),
            key=entry["key"],
            name=entry["name"],
            category=TechCategory(entry["category"]),
            page=entry["page"],
        )
        names = [tech.key, tech.name, entry["name_es"], *entry.get("aliases", [])]
    except (KeyError, ValueError, TypeError) as exc:
        raise ValueError(f"malformed catalog entry {entry!r}: {exc}") from exc
    return tech, names


def load_catalog(path: Path = CATALOG_PATH) -> Catalog:
    """Read the data file and return a Catalog.

    The returned object implements `resolve` (id, css key, English or Spanish name or alias;
    case- and accent-insensitive; raises `UnknownTechError` listing close matches),
    `by_category` and `all`. Raises `FileNotFoundError` if the data file is missing and
    `ValueError` if it is malformed (duplicate ids, unknown category, an alias shared by two
    techs).
    """
    entries = json.loads(path.read_text(encoding="utf-8"))
    techs: list[Tech] = []
    names: dict[TechId, list[str]] = {}
    for entry in entries:
        tech, tech_names = _parse_entry(entry)
        if tech.id in names:
            raise ValueError(f"duplicate tech id {tech.id}")
        techs.append(tech)
        names[tech.id] = tech_names
    return _TechCatalog(techs, names)

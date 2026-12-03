"""Reads `account.toml`, the manifest of the account's paths. Format: see README. Pure data."""

import re
import tomllib
from dataclasses import dataclass
from pathlib import Path as FsPath
from typing import Any

from ogame_bot.planner.errors import DataFileError
from ogame_bot.planner.specs import MAX_PLANET_POSITION, PlayerClass
from ogame_bot.planner.states import DEFAULT_HEAD_ORDER, QueueKind

_COORDS = re.compile(r"[1-9][0-9]*:[1-9][0-9]*:([1-9][0-9]*)", re.ASCII)
_MANIFEST_KEYS = {
    "player_class",
    "research_planet_id",
    "research_path_file",
    "head_order",
    "planet",
    "allocation",  # read by the domain (cargo allocation); the planner ignores its content
    "storage",  # read by the domain (auto storage rule); the planner ignores its content
    "energy",  # read by the domain (auto energy rule); the planner ignores its content
    "economy",  # read by the domain (auto economy rule); the planner ignores its content
}
_PLANET_KEYS = {"id", "coords", "max_temperature", "path_file"}


@dataclass(frozen=True)
class PlanetEntry:
    """One `[[planet]]` of the manifest: id, galaxy coordinates ("g:s:p"), the planet's maximum
    temperature and the path file (relative to the manifest) its planet path is read from."""

    id: int
    coords: str
    max_temperature: int
    path_file: str

    @property
    def position(self) -> int:
        """The planet slot (1..15): the third part of `coords`."""
        match = _COORDS.fullmatch(self.coords)
        if not match or int(match.group(1)) > MAX_PLANET_POSITION:
            raise DataFileError(f"manifest: bad coords {self.coords!r}: expected 'g:s:p'")
        return int(match.group(1))


@dataclass(frozen=True)
class AccountManifest:
    """The account: player class, the planet that runs research, the research path file, the
    order startable queue heads are taken in, and the planets."""

    player_class: PlayerClass
    research_planet_id: int
    research_path_file: str
    head_order: tuple[QueueKind, ...]
    planets: tuple[PlanetEntry, ...]


def parse_manifest(text: str) -> AccountManifest:
    """Parse `account.toml` text. `head_order` defaults to research, building, shipyard.

    DataFileError on invalid TOML, a missing field, a bad `player_class` or queue name, a
    malformed `coords`, duplicate planet ids, or a `research_planet_id` not among the planets.
    """
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise DataFileError(f"manifest: invalid TOML: {exc}") from exc
    unknown = set(data) - _MANIFEST_KEYS
    if unknown:
        raise DataFileError(f"manifest: unknown keys {sorted(unknown)}")
    raw_planets = data.get("planet", [])
    if not isinstance(raw_planets, list):
        raise DataFileError("manifest: `planet` must be an array of tables")
    planets = tuple(_parse_planet(raw) for raw in raw_planets)
    ids = [planet.id for planet in planets]
    if len(set(ids)) != len(ids):
        raise DataFileError(f"manifest: duplicate planet ids {ids}")
    research_planet_id = _need(data, "research_planet_id", int)
    if research_planet_id not in ids:
        raise DataFileError(f"manifest: research_planet_id {research_planet_id} not in {ids}")
    return AccountManifest(
        player_class=_parse_enum(PlayerClass, _need(data, "player_class", str)),
        research_planet_id=research_planet_id,
        research_path_file=_need(data, "research_path_file", str),
        head_order=_parse_head_order(data.get("head_order")),
        planets=planets,
    )


def load_manifest(file: FsPath) -> AccountManifest:
    """`parse_manifest` of the file's text; DataFileError if the file cannot be read."""
    try:
        text = file.read_text(encoding="utf-8")
    except OSError as exc:
        raise DataFileError(f"cannot read manifest {file}: {exc}") from exc
    return parse_manifest(text)


def _need(table: dict[str, Any], key: str, kind: type) -> Any:
    value = table.get(key)
    if not isinstance(value, kind) or isinstance(value, bool):
        raise DataFileError(f"manifest: `{key}` is required and must be {kind.__name__}")
    return value


def _parse_enum(enum_type: Any, value: str) -> Any:
    try:
        return enum_type(value)
    except ValueError:
        raise DataFileError(f"manifest: bad {enum_type.__name__} {value!r}") from None


def _parse_head_order(raw: Any) -> tuple[QueueKind, ...]:
    if raw is None:
        return DEFAULT_HEAD_ORDER
    if not isinstance(raw, list) or not all(isinstance(name, str) for name in raw):
        raise DataFileError("manifest: `head_order` must be a list of queue names")
    order = tuple(_parse_enum(QueueKind, name) for name in raw)
    if len(set(order)) != len(order):
        raise DataFileError(f"manifest: duplicate queue in head_order {list(raw)}")
    return order


def _parse_planet(raw: Any) -> PlanetEntry:
    if not isinstance(raw, dict):
        raise DataFileError("manifest: each [[planet]] must be a table")
    unknown = set(raw) - _PLANET_KEYS
    if unknown:
        raise DataFileError(f"manifest: [[planet]] unknown keys {sorted(unknown)}")
    entry = PlanetEntry(
        id=_need(raw, "id", int),
        coords=_need(raw, "coords", str),
        max_temperature=_need(raw, "max_temperature", int),
        path_file=_need(raw, "path_file", str),
    )
    entry.position  # noqa: B018 - validates the coords at load time
    return entry

"""The account manifest (`paths/<universe>/account.toml`): which planets exist and their paths."""

from dataclasses import dataclass
from pathlib import Path

from ogame_bot.game.contracts import Coords
from ogame_bot.planner.contracts import PlayerClass, QueueKind


@dataclass(frozen=True)
class PlanetEntry:
    """A planet of the manifest: id, coordinates, max temperature and its path file."""

    id: int
    coords: Coords
    max_temperature: int
    path_file: str


@dataclass(frozen=True)
class AccountManifest:
    """Account-level settings: class, research planet and path file, head order, planets."""

    player_class: PlayerClass
    research_planet_id: int
    research_path_file: str
    head_order: tuple[QueueKind, ...]
    planets: tuple[PlanetEntry, ...]


def parse_manifest(text: str) -> AccountManifest:
    """Parse the TOML text; PathError (planner) on a missing field, unknown class or queue,
    duplicate planet ids, or a research planet that is not listed."""
    raise NotImplementedError


def load_manifest(path: Path) -> AccountManifest:
    """Read `path` and `parse_manifest` it."""
    raise NotImplementedError

"""Reads `account.toml`, the manifest of the account's paths. Format: see README. Pure data."""

from dataclasses import dataclass
from pathlib import Path as FsPath

from ogame_bot.planner.specs import PlayerClass
from ogame_bot.planner.states import QueueKind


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
        raise NotImplementedError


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
    raise NotImplementedError


def load_manifest(file: FsPath) -> AccountManifest:
    """`parse_manifest` of the file's text; DataFileError if the file cannot be read."""
    raise NotImplementedError

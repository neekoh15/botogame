"""Reads and writes path files (`research.toml`, `planet-<id>.toml`). Format: see README."""

from pathlib import Path as FsPath

from ogame_bot.planner.paths import Path


def parse_path(text: str) -> Path:
    """Parse the text of a path file into a `Path`.

    `[path]` gives `scope` and `version`; each `[[step]]` becomes a `PathStep` (`queue` parsed
    to `QueueKind`, each `after` ref resolved against the scope with `parse_ref`). DataFileError
    on invalid TOML, a missing field or a bad value, an unknown top-level table or key
    (including a `[[standing]]` section, which is PLANNED) or an unknown key in a
    `[[step]]`; the PathError of a malformed ref or duplicate id is wrapped,
    so callers see one error type for "bad file".
    """
    raise NotImplementedError


def dump_path(path: Path) -> str:
    """Serialize `path` as TOML text that `parse_path` reads back to an equal `Path`.

    Our own small writer (no third-party dependency): fixed key order, one `[[step]]` table per
    step, `after` refs bare when they point into the same path. Empty `phase`/`note` omitted.
    """
    raise NotImplementedError


def load_path(file: FsPath) -> Path:
    """`parse_path` of the file's text; DataFileError if the file cannot be read."""
    raise NotImplementedError


def save_path(path: Path, file: FsPath) -> None:
    """Write `dump_path(path)` to `file` (UTF-8), creating missing parent folders."""
    raise NotImplementedError

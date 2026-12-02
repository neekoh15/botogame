"""Reads and writes the JSON snapshot of the account. Format: see README."""

from pathlib import Path as FsPath

from ogame_bot.planner.states import Snapshot


def parse_snapshot(text: str) -> Snapshot:
    """Parse snapshot JSON into a `Snapshot`. DataFileError on invalid JSON, a missing field, a
    wrong type, or an inconsistent snapshot (the ValueError of `Snapshot` is wrapped)."""
    raise NotImplementedError


def dump_snapshot(snapshot: Snapshot) -> str:
    """Serialize `snapshot` as JSON text that `parse_snapshot` reads back to an equal one."""
    raise NotImplementedError


def load_snapshot(file: FsPath) -> Snapshot:
    """`parse_snapshot` of the file's text; DataFileError if the file cannot be read."""
    raise NotImplementedError


def save_snapshot(snapshot: Snapshot, file: FsPath) -> None:
    """Write `dump_snapshot(snapshot)` to `file` (UTF-8), creating missing parent folders."""
    raise NotImplementedError

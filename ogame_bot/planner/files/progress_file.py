"""Reads and writes `progress.json`: what the runner has recorded about the paths."""

from pathlib import Path as FsPath

from ogame_bot.planner.paths import PathSetProgress


def parse_progress(text: str) -> PathSetProgress:
    """Parse progress JSON into `PathSetProgress`. DataFileError on invalid JSON, a bad step
    reference or a wrong type."""
    raise NotImplementedError


def dump_progress(progress: PathSetProgress) -> str:
    """Serialize `progress` as JSON text that `parse_progress` reads back to an equal value."""
    raise NotImplementedError


def load_progress(file: FsPath) -> PathSetProgress:
    """`parse_progress` of the file's text; an absent file is empty progress. DataFileError if
    it exists but cannot be read or parsed."""
    raise NotImplementedError


def save_progress(progress: PathSetProgress, file: FsPath) -> None:
    """Write `dump_progress(progress)` to `file` (UTF-8), creating missing parent folders."""
    raise NotImplementedError

"""`ProgressRecorder` over `progress.json`: loaded at start, saved after every change."""

from dataclasses import replace
from pathlib import Path as FsPath

from ogame_bot.domain.account import Account
from ogame_bot.planner.contracts import PathSetProgress, StepRef
from ogame_bot.planner.files.progress_file import load_progress, save_progress

PROGRESS_FILE_NAME = "progress.json"


def progress_file_for(manifest_file: FsPath) -> FsPath:
    """`progress.json` next to the manifest (`paths/<universe>/`)."""
    return manifest_file.parent / PROGRESS_FILE_NAME


class JsonProgressRecorder:
    """Keeps the recorded progress in a JSON file. An absent file starts empty."""

    def __init__(self, file: FsPath) -> None:
        self.file = file
        self._progress = load_progress(file)

    @property
    def progress(self) -> PathSetProgress:
        """What is recorded so far (loaded plus changes since)."""
        return self._progress

    def record_done(self, ref: StepRef) -> None:
        """Mark a step as finished and save."""
        self._progress = replace(self._progress, done=self._progress.done | {ref})
        save_progress(self._progress, self.file)

    def record_units(self, ref: StepRef, built: int) -> None:
        """Add `built` units to the count of a shipyard step and save."""
        units = {**self._progress.units_built}
        units[ref] = units.get(ref, 0) + built
        self._progress = replace(self._progress, units_built=units)
        save_progress(self._progress, self.file)

    def restore_into(self, account: Account) -> None:
        """Load the recorded progress into the account's in-memory progress (once, at start)."""
        for ref in self._progress.done:
            account.mark_done(ref)
        for ref, built in self._progress.units_built.items():
            account.add_units(ref, built)

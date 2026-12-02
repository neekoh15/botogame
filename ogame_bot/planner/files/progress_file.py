"""Reads and writes `progress.json`: what the runner has recorded about the paths."""

import json
import os
from pathlib import Path as FsPath
from typing import Any

from ogame_bot.planner.errors import DataFileError, PathError
from ogame_bot.planner.paths import PathSetProgress, StepRef, parse_ref

_REF_SEPARATOR = ":"


def parse_progress(text: str) -> PathSetProgress:
    """Parse progress JSON into `PathSetProgress`. DataFileError on invalid JSON, a bad step
    reference or a wrong type."""
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise DataFileError(f"progress: invalid JSON: {exc}") from exc
    if not isinstance(data, dict) or set(data) - {"done", "units_built"}:
        raise DataFileError("progress: expected an object with `done` and `units_built`")
    done, built = data.get("done", []), data.get("units_built", {})
    if not isinstance(done, list) or not isinstance(built, dict):
        raise DataFileError("progress: `done` must be a list and `units_built` an object")
    try:
        return PathSetProgress(
            done=frozenset(_parse_qualified(ref) for ref in done),
            units_built={_parse_qualified(ref): _parse_count(n) for ref, n in built.items()},
        )
    except PathError as exc:
        raise DataFileError(f"progress: {exc}") from exc


def dump_progress(progress: PathSetProgress) -> str:
    """Serialize `progress` as JSON text that `parse_progress` reads back to an equal value."""
    data = {
        "done": sorted(_ref_text(ref) for ref in progress.done),
        "units_built": {_ref_text(ref): n for ref, n in _sorted_units(progress)},
    }
    return json.dumps(data, indent=2) + "\n"


def load_progress(file: FsPath) -> PathSetProgress:
    """`parse_progress` of the file's text. An absent file is empty progress (a fresh start,
    not an error). DataFileError if it exists but cannot be read or parsed."""
    if not file.exists():
        return PathSetProgress()
    try:
        text = file.read_text(encoding="utf-8")
    except OSError as exc:
        raise DataFileError(f"cannot read progress file {file}: {exc}") from exc
    return parse_progress(text)


def save_progress(progress: PathSetProgress, file: FsPath) -> None:
    """Write `dump_progress(progress)` to `file` (UTF-8), creating missing parent folders."""
    file.parent.mkdir(parents=True, exist_ok=True)
    temp = file.with_name(file.name + ".tmp")
    temp.write_text(dump_progress(progress), encoding="utf-8")
    os.replace(temp, file)


def _sorted_units(progress: PathSetProgress) -> list[tuple[StepRef, int]]:
    return sorted(progress.units_built.items(), key=lambda item: _ref_text(item[0]))


def _ref_text(ref: StepRef) -> str:
    return f"{ref.path_id}{_REF_SEPARATOR}{ref.step_id}"


def _parse_qualified(text: Any) -> StepRef:
    """A progress ref is always qualified ("research:r001"): there is no home path here."""
    if not isinstance(text, str) or _REF_SEPARATOR not in text:
        raise DataFileError(f"progress: step reference must be 'path:step', got {text!r}")
    return parse_ref(text, "")


def _parse_count(value: Any) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise DataFileError(f"progress: unit count must be an integer >= 0, got {value!r}")
    return value

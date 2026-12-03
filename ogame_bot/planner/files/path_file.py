"""Reads and writes path files (`research.toml`, `planet-<id>.toml`). Format: see README."""

import json
import tomllib
from collections.abc import Mapping
from pathlib import Path as FsPath
from typing import Any

from ogame_bot.planner.errors import DataFileError, PathError
from ogame_bot.planner.paths import AUTO_STEP_PREFIX, Path, PathStep, StepRef, parse_ref
from ogame_bot.planner.states import QueueKind

_PATH_KEYS = {"scope", "version"}
_STEP_REQUIRED = ("id", "item", "queue", "target")
_STEP_KEYS = {*_STEP_REQUIRED, "after", "phase", "note"}
_REF_SEPARATOR = ":"
_DEL = chr(0x7F)


def parse_path(text: str) -> Path:
    """Parse the text of a path file into a `Path`.

    `[path]` gives `scope` and `version`; each `[[step]]` becomes a `PathStep` (`queue` parsed
    to `QueueKind`, each `after` ref resolved against the scope with `parse_ref`). DataFileError
    on invalid TOML, a missing field or a bad value, an unknown top-level table or key
    (including a `[[standing]]` section, which is PLANNED) or an unknown key in a
    `[[step]]`; the PathError of a malformed ref or duplicate id is wrapped,
    so callers see one error type for "bad file".
    """
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise DataFileError(f"path: invalid TOML: {exc}") from exc
    unknown = set(data) - {"path", "step"}
    if unknown:
        raise DataFileError(f"path: unknown top-level keys {sorted(unknown)}")
    header = data.get("path")
    if not isinstance(header, dict):
        raise DataFileError("path: missing [path] table")
    _reject_unknown(header, _PATH_KEYS, "[path]")
    scope, version = header.get("scope"), header.get("version")
    if not isinstance(scope, str) or not _is_int(version):
        raise DataFileError("path: [path] needs a text `scope` and an integer `version`")
    raw_steps = data.get("step", [])
    if not isinstance(raw_steps, list):
        raise DataFileError("path: `step` must be an array of tables")
    try:
        steps = tuple(_parse_step(raw, scope) for raw in raw_steps)
        return Path(scope=scope, version=version, steps=steps)
    except PathError as exc:
        raise DataFileError(f"path: {exc}") from exc


def dump_path(path: Path) -> str:
    """Serialize `path` as TOML text that `parse_path` reads back to an equal `Path`.

    Our own small writer (no third-party dependency): fixed key order, one `[[step]]` table per
    step, `after` refs bare when they point into the same path. Empty `phase`/`note` omitted.
    """
    lines = ["[path]", f"scope = {_quote(path.scope)}", f"version = {path.version}"]
    for step in path.steps:
        lines += ["", "[[step]]", f"id = {_quote(step.id)}", f"item = {_quote(step.item)}"]
        lines += [f"queue = {_quote(step.queue.value)}", f"target = {step.target}"]
        if step.after:
            refs = ", ".join(_quote(_ref_text(ref, path.scope)) for ref in step.after)
            lines.append(f"after = [{refs}]")
        if step.phase:
            lines.append(f"phase = {_quote(step.phase)}")
        if step.note:
            lines.append(f"note = {_quote(step.note)}")
    return "\n".join(lines) + "\n"


def load_path(file: FsPath) -> Path:
    """`parse_path` of the file's text; DataFileError if the file cannot be read."""
    try:
        text = file.read_text(encoding="utf-8")
    except OSError as exc:
        raise DataFileError(f"cannot read path file {file}: {exc}") from exc
    return parse_path(text)


def save_path(path: Path, file: FsPath) -> None:
    """Write `dump_path(path)` to `file` (UTF-8), creating missing parent folders."""
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(dump_path(path), encoding="utf-8")


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _reject_unknown(table: Mapping[str, Any], allowed: set[str], where: str) -> None:
    unknown = set(table) - allowed
    if unknown:
        raise DataFileError(f"path: {where}: unknown keys {sorted(unknown)}")


def _parse_step(raw: Any, scope: str) -> PathStep:
    if not isinstance(raw, dict):
        raise DataFileError("path: each [[step]] must be a table")
    _reject_unknown(raw, _STEP_KEYS, "[[step]]")
    missing = [key for key in _STEP_REQUIRED if key not in raw]
    if missing:
        raise DataFileError(f"path: [[step]] {raw.get('id', '?')!r} lacks {missing}")
    after = raw.get("after", [])
    if isinstance(raw["id"], str) and raw["id"].startswith(AUTO_STEP_PREFIX):
        raise DataFileError(
            f"path: step {raw['id']!r}: the `{AUTO_STEP_PREFIX}` id prefix is reserved"
        )
    texts = [raw["id"], raw["item"], raw["queue"], raw.get("phase", ""), raw.get("note", "")]
    if not all(isinstance(t, str) for t in texts):
        raise DataFileError(f"path: step {raw['id']!r}: text fields must be strings")
    if not _is_int(raw["target"]):
        raise DataFileError(f"path: step {raw['id']!r}: target must be an integer")
    if not isinstance(after, list) or not all(isinstance(r, str) for r in after):
        raise DataFileError(f"path: step {raw['id']!r}: `after` must be a list of strings")
    try:
        queue = QueueKind(raw["queue"])
    except ValueError:
        raise DataFileError(f"path: step {raw['id']!r}: bad queue {raw['queue']!r}") from None
    return PathStep(
        id=raw["id"],
        item=raw["item"],
        queue=queue,
        target=raw["target"],
        after=tuple(parse_ref(ref, scope) for ref in after),
        phase=raw.get("phase", ""),
        note=raw.get("note", ""),
    )


def _quote(text: str) -> str:
    """A TOML basic string (JSON escapes are a valid subset; TOML also forbids a raw DEL)."""
    return json.dumps(text, ensure_ascii=False).replace(_DEL, r"\u007f")


def _ref_text(ref: StepRef, scope: str) -> str:
    if ref.path_id == scope:
        return ref.step_id
    return f"{ref.path_id}{_REF_SEPARATOR}{ref.step_id}"

"""The account manifest (`paths/<universe>/account.toml`): the planner's parser, re-exported,
plus the domain's own `[allocation]` table.

The planner module is the source of truth for the manifest proper; it accepts the `[allocation]`
table but ignores its content, which is parsed here.
"""

import tomllib
from pathlib import Path as FsPath
from typing import Any

from ogame_bot.domain.allocation import AllocationConfig, SinkTarget
from ogame_bot.domain.ship_keys import FORBIDDEN_BUILD_KEYS
from ogame_bot.planner.errors import DataFileError
from ogame_bot.planner.files.manifest_file import (
    AccountManifest,
    PlanetEntry,
    load_manifest,
    parse_manifest,
)

__all__ = [
    "AccountManifest",
    "PlanetEntry",
    "load_allocation",
    "load_manifest",
    "parse_allocation",
    "parse_manifest",
]

_ALLOCATION = "allocation"
_ALLOCATION_KEYS = {"top_score", "cargo_margin", "max_find_override", "shipyard_sinks"}
_SINK_KEYS = {"key", "amount"}


def parse_allocation(text: str) -> AllocationConfig:
    """The `[allocation]` table of an `account.toml` text; the defaults when it is absent.

    DataFileError on invalid TOML, an unknown key, a value of the wrong type or out of range,
    or a sink that names a combat ship or a probe.
    """
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise DataFileError(f"manifest: invalid TOML: {exc}") from exc
    raw = data.get(_ALLOCATION)
    if raw is None:
        return AllocationConfig()
    if not isinstance(raw, dict):
        raise DataFileError("manifest: `allocation` must be a table")
    unknown = set(raw) - _ALLOCATION_KEYS
    if unknown:
        raise DataFileError(f"manifest: [allocation] unknown keys {sorted(unknown)}")
    defaults = AllocationConfig()
    return AllocationConfig(
        top_score=_int(raw, "top_score", defaults.top_score, minimum=1),
        cargo_margin=_margin(raw.get("cargo_margin", defaults.cargo_margin)),
        max_find_override=_optional_int(raw, "max_find_override"),
        shipyard_sinks=_sinks(raw.get("shipyard_sinks", [])),
    )


def load_allocation(file: FsPath) -> AllocationConfig:
    """`parse_allocation` of the file's text; DataFileError if the file cannot be read."""
    return parse_allocation(_read(file))


def _read(file: FsPath) -> str:
    try:
        return file.read_text(encoding="utf-8")
    except OSError as exc:
        raise DataFileError(f"cannot read manifest {file}: {exc}") from exc


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _int(raw: dict[str, Any], key: str, default: int, *, minimum: int) -> int:
    value = raw.get(key, default)
    if not _is_int(value) or value < minimum:
        raise DataFileError(f"manifest: [allocation] `{key}` must be an integer >= {minimum}")
    return value


def _optional_int(raw: dict[str, Any], key: str) -> int | None:
    if key not in raw:
        return None
    return _int(raw, key, 0, minimum=1)


def _margin(value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float) or value < 0:
        raise DataFileError("manifest: [allocation] `cargo_margin` must be a number >= 0")
    return float(value)


def _sinks(raw: Any) -> tuple[SinkTarget, ...]:
    if not isinstance(raw, list):
        raise DataFileError("manifest: [allocation] `shipyard_sinks` must be a list of tables")
    return tuple(_sink(entry) for entry in raw)


def _sink(entry: Any) -> SinkTarget:
    if not isinstance(entry, dict):
        raise DataFileError("manifest: each shipyard sink must be a table {key, amount}")
    unknown = set(entry) - _SINK_KEYS
    if unknown:
        raise DataFileError(f"manifest: shipyard sink unknown keys {sorted(unknown)}")
    key = entry.get("key")
    if not isinstance(key, str) or not key:
        raise DataFileError("manifest: shipyard sink `key` must be a ship key")
    if key in FORBIDDEN_BUILD_KEYS:
        raise DataFileError(
            f"manifest: shipyard sink {key!r}: combat ships and probes are never built"
        )
    return SinkTarget(key, _int(entry, "amount", 0, minimum=1))

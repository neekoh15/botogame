"""The account manifest (`paths/<universe>/account.toml`): the planner's parser, re-exported,
plus the domain's own `[allocation]` table.

The planner module is the source of truth for the manifest proper; it accepts the `[allocation]`
table but ignores its content, which is parsed here.
"""

import tomllib
from pathlib import Path as FsPath
from typing import Any

from ogame_bot.domain.allocation import DEFAULT_MAX_PER_ORDER, AllocationConfig, SinkTarget
from ogame_bot.domain.ship_keys import FORBIDDEN_BUILD_KEYS
from ogame_bot.planner.auto.contracts import (
    DEFAULT_FILL_RATIO,
    AutoConfig,
    EconomyConfig,
    EnergyConfig,
    StorageConfig,
)
from ogame_bot.planner.errors import DataFileError
from ogame_bot.planner.files.manifest_file import (
    AccountManifest,
    PlanetEntry,
    load_manifest,
    parse_manifest,
)
from ogame_bot.planner.specs import ResourceKind

__all__ = [
    "AccountManifest",
    "PlanetEntry",
    "load_allocation",
    "load_auto_config",
    "load_manifest",
    "parse_allocation",
    "parse_auto_config",
    "parse_manifest",
]

_ALLOCATION = "allocation"
_ALLOCATION_KEYS = {
    "top_score",
    "cargo_margin",
    "max_find_override",
    "shipyard_sinks",
    "cargo_first",
    "cargo_share",
    "max_per_order",
}
_SINK_KEYS = {"key", "amount"}
_STORAGE = "storage"
_ENERGY = "energy"
_STORAGE_KEYS = {"max", "fill_ratio"}
_ENERGY_KEYS = {"enabled"}
_ECONOMY = "economy"
_ECONOMY_KEYS = {"enabled", "tolerance_minutes", "max_solar_level"}
_STORAGE_RESOURCES = (ResourceKind.METAL, ResourceKind.CRYSTAL, ResourceKind.DEUTERIUM)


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
        cargo_first=_flag(raw.get("cargo_first", defaults.cargo_first)),
        cargo_share=_share(raw.get("cargo_share", defaults.cargo_share)),
        max_per_order=_max_per_order(raw.get("max_per_order")),
    )


def load_allocation(file: FsPath) -> AllocationConfig:
    """`parse_allocation` of the file's text; DataFileError if the file cannot be read."""
    return parse_allocation(_read(file))


def parse_auto_config(text: str) -> AutoConfig:
    """The optional `[storage]`, `[energy]` and `[economy]` tables of an `account.toml` text; a
    missing table leaves its rule off (None).

    DataFileError on invalid TOML, an unknown key, a missing or negative cap, a `fill_ratio`
    outside (0, 1] or a value of the wrong type.
    """
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise DataFileError(f"manifest: invalid TOML: {exc}") from exc
    return AutoConfig(
        storage=_storage(_table(data, _STORAGE, _STORAGE_KEYS)),
        energy=_energy(_table(data, _ENERGY, _ENERGY_KEYS)),
        economy=_economy(_table(data, _ECONOMY, _ECONOMY_KEYS)),
    )


def load_auto_config(file: FsPath) -> AutoConfig:
    """`parse_auto_config` of the file's text; DataFileError if the file cannot be read."""
    return parse_auto_config(_read(file))


def _table(data: dict[str, Any], name: str, allowed: set[str]) -> dict[str, Any] | None:
    raw = data.get(name)
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise DataFileError(f"manifest: `{name}` must be a table")
    unknown = set(raw) - allowed
    if unknown:
        raise DataFileError(f"manifest: [{name}] unknown keys {sorted(unknown)}")
    return raw


def _storage(raw: dict[str, Any] | None) -> StorageConfig | None:
    if raw is None:
        return None
    caps = raw.get("max")
    if not isinstance(caps, dict):
        raise DataFileError("manifest: [storage] `max` must be a table {metal, crystal, deuterium}")
    names = {kind.value for kind in _STORAGE_RESOURCES}
    if set(caps) != names:
        raise DataFileError(f"manifest: [storage] max needs exactly {sorted(names)}")
    for name, level in caps.items():
        if not _is_int(level) or level < 0:
            raise DataFileError(f"manifest: [storage] max `{name}` must be an integer >= 0")
    ratio = raw.get("fill_ratio", DEFAULT_FILL_RATIO)
    if isinstance(ratio, bool) or not isinstance(ratio, int | float) or not 0 < ratio <= 1:
        raise DataFileError("manifest: [storage] `fill_ratio` must be a number in (0, 1]")
    return StorageConfig(
        caps={kind: caps[kind.value] for kind in _STORAGE_RESOURCES}, fill_ratio=float(ratio)
    )


def _energy(raw: dict[str, Any] | None) -> EnergyConfig | None:
    if raw is None:
        return None
    enabled = raw.get("enabled", True)
    if not isinstance(enabled, bool):
        raise DataFileError("manifest: [energy] `enabled` must be true or false")
    return EnergyConfig(enabled=enabled)


def _economy(raw: dict[str, Any] | None) -> EconomyConfig | None:
    if raw is None:
        return None
    enabled = raw.get("enabled", True)
    if not isinstance(enabled, bool):
        raise DataFileError("manifest: [economy] `enabled` must be true or false")
    tolerance = raw.get("tolerance_minutes", 0.0)
    if isinstance(tolerance, bool) or not isinstance(tolerance, int | float) or tolerance < 0:
        raise DataFileError("manifest: [economy] `tolerance_minutes` must be a number >= 0")
    max_solar = raw.get("max_solar_level", EconomyConfig.max_solar_level)
    if not _is_int(max_solar) or max_solar < 1:
        raise DataFileError("manifest: [economy] `max_solar_level` must be an integer >= 1")
    return EconomyConfig(enabled, float(tolerance), max_solar)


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


def _share(value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float) or not 0 < value <= 1:
        raise DataFileError("manifest: [allocation] `cargo_share` must be a number in (0, 1]")
    return float(value)


def _flag(value: Any) -> bool:
    if not isinstance(value, bool):
        raise DataFileError("manifest: [allocation] `cargo_first` must be true or false")
    return value


def _max_per_order(raw: Any) -> dict[str, int]:
    """The defaults, with the keys the table sets replaced."""
    limits = dict(DEFAULT_MAX_PER_ORDER)
    if raw is None:
        return limits
    if not isinstance(raw, dict):
        raise DataFileError("manifest: [allocation] `max_per_order` must be a table")
    unknown = set(raw) - set(limits)
    if unknown:
        raise DataFileError(f"manifest: [allocation] max_per_order unknown keys {sorted(unknown)}")
    for key, amount in raw.items():
        if not _is_int(amount) or amount < 1:
            raise DataFileError(
                f"manifest: [allocation] max_per_order `{key}` must be an integer >= 1"
            )
        limits[key] = amount
    return limits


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

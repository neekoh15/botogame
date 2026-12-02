"""Reads `formulas.toml` (constants and item specs) into `GameRules`. Format: see README."""

import tomllib
from collections.abc import Mapping
from dataclasses import fields
from pathlib import Path as FsPath
from typing import Any

from ogame_bot.game.models import Cost, TechCategory
from ogame_bot.planner.errors import DataFileError
from ogame_bot.planner.specs import (
    FormulaConstants,
    GameRules,
    ItemSpec,
    ProductionSpec,
    ResourceKind,
    RoundMode,
    StorageSpec,
    UniverseParams,
)

DEFAULT_FORMULAS_PATH = FsPath(__file__).resolve().parents[1] / "data" / "formulas.toml"
"""The formulas file shipped with the planner."""

_COST_FIELDS = ("metal", "crystal", "deuterium")
_ITEM_FIELDS = {
    "category",
    "cost",
    "factor",
    "round_to",
    "round_mode",
    "requires",
    "production",
    "storage",
    "early_level_discount",
    "cargo",
}
_RESOURCE_MAP_CONSTANTS = {"position_bonus", "plasma_bonus_per_level"}


def parse_rules(text: str, universe: UniverseParams) -> GameRules:
    """Build `GameRules` from `formulas.toml` text and the universe parameters.

    `[constants]` overrides `FormulaConstants` defaults; each `[items.<key>]` becomes an
    `ItemSpec`. DataFileError on invalid TOML, an unknown field, a bad category/round_mode/
    resource name, or a `requires` key that is not an item of the file.
    """
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise DataFileError(f"formulas: invalid TOML: {exc}") from exc
    unknown = set(data) - {"constants", "items"}
    if unknown:
        raise DataFileError(f"formulas: unknown top-level keys {sorted(unknown)}")
    constants = _parse_constants(data.get("constants", {}))
    raw_items = _as_table(data.get("items", {}), "items")
    items = {key: _parse_item(key, raw) for key, raw in raw_items.items()}
    for spec in items.values():
        for needed in spec.requires:
            if needed not in items:
                raise DataFileError(f"formulas: {spec.key} requires unknown item {needed!r}")
    return GameRules(constants=constants, universe=universe, items=items)


def load_rules(file: FsPath, universe: UniverseParams) -> GameRules:
    """`parse_rules` of the file's text; DataFileError if the file cannot be read."""
    try:
        text = file.read_text(encoding="utf-8")
    except OSError as exc:
        raise DataFileError(f"cannot read formulas file {file}: {exc}") from exc
    return parse_rules(text, universe)


def _as_table(value: Any, where: str) -> Mapping[str, Any]:
    if not isinstance(value, dict):
        raise DataFileError(f"formulas: {where} must be a table")
    return value


def _parse_constants(raw: Any) -> FormulaConstants:
    table = dict(_as_table(raw, "constants"))
    unknown = set(table) - {f.name for f in fields(FormulaConstants)}
    if unknown:
        raise DataFileError(f"formulas: unknown constants {sorted(unknown)}")
    for name in _RESOURCE_MAP_CONSTANTS & set(table):
        table[name] = _parse_resource_map(name, table[name])
    return FormulaConstants(**table)


def _parse_resource_map(name: str, raw: Any) -> dict[ResourceKind, Any]:
    """`{resource: value}`; a value that is a table maps a position (int) to a number."""
    result: dict[ResourceKind, Any] = {}
    for resource, value in _as_table(raw, f"constants.{name}").items():
        kind = _parse_enum(ResourceKind, resource, f"constants.{name}")
        result[kind] = _parse_positions(value) if isinstance(value, dict) else value
    return result


def _parse_positions(raw: Mapping[str, Any]) -> dict[int, float]:
    try:
        return {int(position): float(bonus) for position, bonus in raw.items()}
    except (TypeError, ValueError) as exc:
        raise DataFileError(f"formulas: bad position bonus table: {exc}") from exc


def _parse_enum(enum_type: Any, value: Any, where: str) -> Any:
    try:
        return enum_type(value)
    except ValueError:
        raise DataFileError(f"formulas: {where}: bad {enum_type.__name__} {value!r}") from None


def _parse_item(key: str, raw: Any) -> ItemSpec:
    table = _as_table(raw, f"items.{key}")
    unknown = set(table) - _ITEM_FIELDS
    if unknown:
        raise DataFileError(f"formulas: {key}: unknown fields {sorted(unknown)}")
    if "category" not in table:
        raise DataFileError(f"formulas: {key}: missing category")
    try:
        return ItemSpec(
            key=key,
            category=_parse_enum(TechCategory, table["category"], key),
            base_cost=_parse_cost(key, table.get("cost", {})),
            factor=table.get("factor", 1.0),
            round_to=table.get("round_to", 1),
            round_mode=_parse_enum(RoundMode, table.get("round_mode", "floor"), key),
            requires=_parse_requires(key, table.get("requires", {})),
            production=_parse_production(key, table.get("production")),
            storage=_parse_storage(key, table.get("storage")),
            early_level_discount=table.get("early_level_discount", False),
            cargo=table.get("cargo", 0),
        )
    except (TypeError, ValueError) as exc:
        raise DataFileError(f"formulas: {key}: {exc}") from exc


def _parse_cost(key: str, raw: Any) -> Cost:
    table = _as_table(raw, f"{key}.cost")
    unknown = set(table) - set(_COST_FIELDS)
    if unknown:
        raise DataFileError(f"formulas: {key}: unknown cost fields {sorted(unknown)}")
    return Cost(**table)


def _parse_requires(key: str, raw: Any) -> dict[str, int]:
    table = _as_table(raw, f"{key}.requires")
    if not all(isinstance(level, int) and level >= 1 for level in table.values()):
        raise DataFileError(f"formulas: {key}: requires levels must be integers >= 1")
    return dict(table)


def _parse_production(key: str, raw: Any) -> ProductionSpec | None:
    if raw is None:
        return None
    table = dict(_as_table(raw, f"{key}.production"))
    unknown = set(table) - {f.name for f in fields(ProductionSpec)}
    if unknown:
        raise DataFileError(f"formulas: {key}: unknown production fields {sorted(unknown)}")
    if "output" not in table:
        raise DataFileError(f"formulas: {key}: production needs an output")
    table["output"] = _parse_enum(ResourceKind, table["output"], f"{key}.production")
    return ProductionSpec(**table)


def _parse_storage(key: str, raw: Any) -> StorageSpec | None:
    if raw is None:
        return None
    table = _as_table(raw, f"{key}.storage")
    if set(table) != {"resource"}:
        raise DataFileError(f"formulas: {key}: storage takes exactly `resource`")
    return StorageSpec(_parse_enum(ResourceKind, table["resource"], f"{key}.storage"))

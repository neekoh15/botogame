"""Reads `formulas.toml` (constants and item specs) into `GameRules`. Format: see README."""

from pathlib import Path as FsPath

from ogame_bot.planner.specs import GameRules, UniverseParams

DEFAULT_FORMULAS_PATH = FsPath(__file__).resolve().parents[1] / "data" / "formulas.toml"
"""The formulas file shipped with the planner."""


def parse_rules(text: str, universe: UniverseParams) -> GameRules:
    """Build `GameRules` from `formulas.toml` text and the universe parameters.

    `[constants]` overrides `FormulaConstants` defaults; each `[items.<key>]` becomes an
    `ItemSpec`. DataFileError on invalid TOML, an unknown field, a bad category/round_mode/
    resource name, or a `requires` key that is not an item of the file.
    """
    raise NotImplementedError


def load_rules(file: FsPath, universe: UniverseParams) -> GameRules:
    """`parse_rules` of the file's text; DataFileError if the file cannot be read."""
    raise NotImplementedError

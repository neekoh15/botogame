"""Wiring of the universe speeds: the live server data, with the per-universe cache as fallback."""

from pathlib import Path

from ogame_bot.config import Settings
from ogame_bot.planner.contracts import UniverseParams
from ogame_bot.universe_params import CACHE_FILE_NAME, fetch_server_data, resolve_universe_params


def load_universe(settings: Settings, paths_dir: Path) -> UniverseParams:
    """Speeds of the universe (fetch with 10 s timeout, else cached); DataFileError if neither."""
    cache_file = paths_dir / settings.universe.label / CACHE_FILE_NAME
    return resolve_universe_params(settings.universe.host, cache_file, fetch_server_data)

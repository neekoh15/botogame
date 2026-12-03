"""Universe speeds at startup: the public serverData.xml, with the last good copy as fallback."""

import logging
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path

from ogame_bot.planner.errors import DataFileError
from ogame_bot.planner.files.server_data import load_server_data, parse_server_data
from ogame_bot.planner.specs import UniverseParams

log = logging.getLogger("ogame_bot")

SERVER_DATA_PATH = "/api/serverData.xml"
CACHE_FILE_NAME = "serverData.xml"
FETCH_TIMEOUT_SECONDS = 10
USER_AGENT = "Mozilla/5.0 (compatible; ogame-bot)"

Fetch = Callable[[str], str]


def fetch_server_data(host: str) -> str:
    """GET the universe's public serverData.xml: no cookies, generic User-Agent, 10 s timeout."""
    request = urllib.request.Request(
        f"https://{host}{SERVER_DATA_PATH}", headers={"User-Agent": USER_AGENT}
    )
    with urllib.request.urlopen(request, timeout=FETCH_TIMEOUT_SECONDS) as response:
        return response.read().decode("utf-8")


def resolve_universe_params(host: str, cache_file: Path, fetch: Fetch) -> UniverseParams:
    """Parameters from a fresh fetch (saved to `cache_file`), else from the cached copy.

    DataFileError when neither works: the bot must not run with guessed speeds.
    """
    try:
        text = fetch(host)
        params = parse_server_data(text)
    except (OSError, urllib.error.URLError, UnicodeDecodeError, DataFileError) as error:
        log.warning("No se pudo leer serverData.xml de %s (%s): uso la copia guardada", host, error)
        return _from_cache(host, cache_file)
    cache_file.parent.mkdir(parents=True, exist_ok=True)
    cache_file.write_text(text, encoding="utf-8")
    return _logged(params)


def _from_cache(host: str, cache_file: Path) -> UniverseParams:
    try:
        return _logged(load_server_data(cache_file))
    except DataFileError as error:
        raise DataFileError(
            f"No se pudo obtener la velocidad del universo: {host} no respondió y no hay copia "
            f"válida en {cache_file} ({error})"
        ) from error


def _logged(params: UniverseParams) -> UniverseParams:
    log.info(
        "Universo: velocidad economia x%g, investigacion x%g (bonus explorador: "
        "investigacion %g, expediciones %g)",
        params.economy_speed,
        params.research_speed,
        params.explorer_research_bonus,
        params.explorer_expedition_bonus,
    )
    return params

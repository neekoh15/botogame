"""Settings loaded from the environment (.env), including the parsed universe."""

import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

from dotenv import load_dotenv

DEFAULT_UNIVERSE_URL = (
    "https://s279-en.ogame.gameforge.com/game/index.php?page=ingame&component=overview"
)
DEFAULT_PROFILE_DIR = "~/ogame-profiles/s279-en"
DEFAULT_LOBBY_LANG = "en_GB"
DEFAULT_CHECK_INTERVAL_SECONDS = 60.0
DEFAULT_LOG_FILE = "logs/ogame_bot.log"

_HOST_PATTERN = re.compile(r"^s(?P<number>\d+)-(?P<language>[a-z]{2,3})\.ogame\.gameforge\.com$")
_TRUE_VALUES = {"1", "true", "yes", "on"}
_FALSE_VALUES = {"0", "false", "no", "off", ""}


class ConfigError(ValueError):
    """Raised when a setting is missing or invalid."""


@dataclass(frozen=True)
class Universe:
    number: int
    language: str
    base_url: str
    start_url: str

    @property
    def host(self) -> str:
        return urlparse(self.base_url).netloc

    @property
    def label(self) -> str:
        return f"s{self.number}-{self.language}"


@dataclass(frozen=True)
class Settings:
    universe: Universe
    profile_dir: Path
    headless: bool
    lobby_lang: str
    check_interval: float
    log_file: Path


def parse_universe_url(url: str) -> Universe:
    """Derive server number, language and base URL from a game URL."""
    parsed = urlparse(url.strip())
    match = _HOST_PATTERN.match(parsed.hostname or "")
    if parsed.scheme != "https" or match is None:
        raise ConfigError(
            f"OGAME_UNIVERSE_URL invalida: {url!r} "
            "(se espera https://s<numero>-<idioma>.ogame.gameforge.com/...)"
        )
    return Universe(
        number=int(match["number"]),
        language=match["language"],
        base_url=f"https://{parsed.hostname}",
        start_url=url.strip(),
    )


def _parse_bool(name: str, raw: str) -> bool:
    value = raw.strip().lower()
    if value in _TRUE_VALUES:
        return True
    if value in _FALSE_VALUES:
        return False
    raise ConfigError(f"{name} debe ser true/false, recibido {raw!r}")


def _parse_positive_float(name: str, raw: str) -> float:
    try:
        value = float(raw)
    except ValueError:
        raise ConfigError(f"{name} debe ser un numero, recibido {raw!r}") from None
    if value <= 0:
        raise ConfigError(f"{name} debe ser mayor que 0, recibido {raw!r}")
    return value


def _parse_lobby_lang(raw: str) -> str:
    value = raw.strip()
    if not value:
        raise ConfigError("OGAME_LOBBY_LANG no puede estar vacio")
    return value


def settings_from_env(env: Mapping[str, str]) -> Settings:
    """Build Settings from a mapping of environment variables."""
    return Settings(
        universe=parse_universe_url(env.get("OGAME_UNIVERSE_URL", DEFAULT_UNIVERSE_URL)),
        profile_dir=Path(env.get("OGAME_PROFILE_DIR", DEFAULT_PROFILE_DIR)).expanduser(),
        headless=_parse_bool("OGAME_HEADLESS", env.get("OGAME_HEADLESS", "false")),
        lobby_lang=_parse_lobby_lang(env.get("OGAME_LOBBY_LANG", DEFAULT_LOBBY_LANG)),
        check_interval=_parse_positive_float(
            "OGAME_SESSION_CHECK_INTERVAL",
            env.get("OGAME_SESSION_CHECK_INTERVAL", str(DEFAULT_CHECK_INTERVAL_SECONDS)),
        ),
        log_file=Path(env.get("OGAME_LOG_FILE", DEFAULT_LOG_FILE)).expanduser(),
    )


def load_settings() -> Settings:
    """Load .env (if present) and return the settings."""
    load_dotenv()
    return settings_from_env(os.environ)

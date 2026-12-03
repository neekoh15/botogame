"""Settings loaded from the environment (.env), including the parsed universe."""

import os
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse

from dotenv import load_dotenv

from ogame_bot.defense.config import DefenseConfig, DefenseMode

DEFAULT_UNIVERSE_URL = (
    "https://s279-en.ogame.gameforge.com/game/index.php?page=ingame&component=overview"
)
DEFAULT_PROFILE_DIR = "~/ogame-profiles/s279-en"
DEFAULT_LOBBY_LANG = "en_GB"
DEFAULT_CDP_PORT = 9333
DEFAULT_DEBUG_API_PORT = 8765
DEBUG_API_DISABLED = 0
DEFAULT_CHECK_INTERVAL_SECONDS = 60.0
DEFAULT_LOG_FILE = "logs/ogame_bot.log"
DEFAULT_EXPEDITIONS_LOG = "logs/expeditions.jsonl"
DEFAULT_TICKS_LOG = "logs/ticks.jsonl"
DEFAULT_DAILY_DIR = "logs"
DEFAULT_METRICS_STATE_FILE = "logs/metrics_state.json"
DEFAULT_ALERTS_LOG = "logs/alerts.jsonl"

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
    expeditions_log: Path
    ticks_log: Path
    daily_dir: Path
    metrics_state_file: Path
    cdp_port: int = DEFAULT_CDP_PORT
    chrome_path: Path | None = None
    defense: DefenseConfig = field(default_factory=DefenseConfig)
    debug_api_port: int = DEFAULT_DEBUG_API_PORT
    alerts_log: Path = Path(DEFAULT_ALERTS_LOG)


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


def _parse_port(name: str, raw: str) -> int:
    try:
        value = int(raw)
    except ValueError:
        raise ConfigError(f"{name} debe ser un puerto (entero), recibido {raw!r}") from None
    if not 1024 <= value <= 65535:
        raise ConfigError(f"{name} debe estar entre 1024 y 65535, recibido {raw!r}")
    return value


def _parse_debug_api_port(raw: str) -> int:
    """0 turns the debug API off; any other value is a regular port."""
    if raw.strip() == str(DEBUG_API_DISABLED):
        return DEBUG_API_DISABLED
    return _parse_port("OGAME_DEBUG_API_PORT", raw)


def _parse_seconds(env: Mapping[str, str], name: str, default: int) -> int:
    raw = env.get(name, str(default))
    try:
        return int(raw)
    except ValueError:
        raise ConfigError(f"{name} debe ser un entero (segundos), recibido {raw!r}") from None


def _parse_defense(env: Mapping[str, str]) -> DefenseConfig:
    defaults = DefenseConfig()
    raw_mode = env.get("OGAME_DEFENSE_MODE", defaults.mode.value).strip().lower()
    try:
        mode = DefenseMode(raw_mode)
    except ValueError:
        allowed = "|".join(m.value for m in DefenseMode)
        raise ConfigError(f"OGAME_DEFENSE_MODE debe ser {allowed}, recibido {raw_mode!r}") from None
    act_window = _parse_seconds(env, "OGAME_DEFENSE_ACT_WINDOW_S", defaults.act_window_s)
    depart = _parse_seconds(env, "OGAME_DEFENSE_DEPART_BEFORE_S", defaults.depart_before_s)
    land = _parse_seconds(env, "OGAME_DEFENSE_LAND_AFTER_S", defaults.land_after_s)
    drill = _parse_bool("OGAME_DEFENSE_DRILL", env.get("OGAME_DEFENSE_DRILL", "false"))
    try:
        return DefenseConfig(mode, act_window, depart, land, drill)
    except ValueError as error:
        raise ConfigError(str(error)) from None


def _path(env: Mapping[str, str], name: str, default: str) -> Path:
    return Path(env.get(name, default)).expanduser()


def _optional_path(env: Mapping[str, str], name: str) -> Path | None:
    raw = env.get(name, "").strip()
    return Path(raw).expanduser() if raw else None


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
        log_file=_path(env, "OGAME_LOG_FILE", DEFAULT_LOG_FILE),
        expeditions_log=_path(env, "OGAME_EXPEDITIONS_LOG", DEFAULT_EXPEDITIONS_LOG),
        ticks_log=_path(env, "OGAME_TICKS_LOG", DEFAULT_TICKS_LOG),
        daily_dir=_path(env, "OGAME_DAILY_DIR", DEFAULT_DAILY_DIR),
        metrics_state_file=_path(env, "OGAME_METRICS_STATE_FILE", DEFAULT_METRICS_STATE_FILE),
        cdp_port=_parse_port("OGAME_CDP_PORT", env.get("OGAME_CDP_PORT", str(DEFAULT_CDP_PORT))),
        chrome_path=_optional_path(env, "OGAME_CHROME_PATH"),
        defense=_parse_defense(env),
        alerts_log=_path(env, "OGAME_ALERTS_LOG", DEFAULT_ALERTS_LOG),
        debug_api_port=_parse_debug_api_port(
            env.get("OGAME_DEBUG_API_PORT", str(DEFAULT_DEBUG_API_PORT))
        ),
    )


def load_settings() -> Settings:
    """Load .env (if present) and return the settings."""
    load_dotenv()
    return settings_from_env(os.environ)

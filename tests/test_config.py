import pytest

from ogame_bot.config import ConfigError, parse_universe_url, settings_from_env

GAME_URL = "https://s279-en.ogame.gameforge.com/game/index.php?page=ingame&component=overview"


def test_parse_universe_url_derives_number_language_and_base():
    universe = parse_universe_url(GAME_URL)
    assert universe.number == 279
    assert universe.language == "en"
    assert universe.base_url == "https://s279-en.ogame.gameforge.com"


@pytest.mark.parametrize(
    "url",
    [
        "",
        "not a url",
        "https://lobby.ogame.gameforge.com/en_GB/hub",
        "http://s279-en.ogame.gameforge.com/game/index.php",
        "https://s279-en.evil.com/game/index.php",
    ],
)
def test_parse_universe_url_rejects_invalid(url):
    with pytest.raises(ConfigError, match="OGAME_UNIVERSE_URL"):
        parse_universe_url(url)


def test_settings_from_env_reads_overrides():
    settings = settings_from_env(
        {
            "OGAME_UNIVERSE_URL": "https://s12-es.ogame.gameforge.com/game/index.php",
            "OGAME_HEADLESS": "true",
            "OGAME_SESSION_CHECK_INTERVAL": "15",
        }
    )
    assert settings.universe.number == 12
    assert settings.universe.language == "es"
    assert settings.headless is True
    assert settings.check_interval == 15.0


@pytest.mark.parametrize(
    "env",
    [
        {"OGAME_HEADLESS": "maybe"},
        {"OGAME_SESSION_CHECK_INTERVAL": "abc"},
        {"OGAME_SESSION_CHECK_INTERVAL": "0"},
        {"OGAME_LOBBY_LANG": "  "},
    ],
)
def test_settings_from_env_rejects_bad_values(env):
    with pytest.raises(ConfigError):
        settings_from_env(env)

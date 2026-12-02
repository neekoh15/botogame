import pytest

from ogame_bot.config import parse_universe_url
from ogame_bot.gameforge import (
    AccountNotFoundError,
    extract_token,
    is_in_game_url,
    select_account,
    strip_query,
)

UNIVERSE = parse_universe_url("https://s279-en.ogame.gameforge.com/game/index.php")
NOW = 1_000_000.0


def _cookie(name="gf-token-production", value="abc", domain=".gameforge.com", expires=-1):
    return {"name": name, "value": value, "domain": domain, "expires": expires}


def test_extract_token_returns_value():
    cookies = [_cookie(name="other", value="x"), _cookie(value="tok", expires=NOW + 100)]
    assert extract_token(cookies, now=NOW) == "tok"


def test_extract_token_session_cookie_never_expires():
    assert extract_token([_cookie(value="tok", expires=-1)], now=NOW) == "tok"


@pytest.mark.parametrize(
    "cookies",
    [
        [],
        [_cookie(name="other")],
        [_cookie(expires=NOW - 1)],
        [_cookie(domain=".example.com")],
        [_cookie(value="")],
    ],
)
def test_extract_token_none_when_missing_or_expired(cookies):
    assert extract_token(cookies, now=NOW) is None


def test_strip_query_removes_query_and_fragment():
    url = "https://s279-en.ogame.gameforge.com/game/index.php?page=x&token=secret#frag"
    assert strip_query(url) == "https://s279-en.ogame.gameforge.com/game/index.php"


def _account(number, language, account_id):
    return {"id": account_id, "server": {"number": number, "language": language}}


def test_select_account_matches_number_and_language():
    accounts = [_account(279, "es", 1), _account(100, "en", 2), _account(279, "en", 3)]
    assert select_account(accounts, UNIVERSE)["id"] == 3


def test_select_account_error_names_universe():
    with pytest.raises(AccountNotFoundError, match="s279-en"):
        select_account([_account(100, "en", 2)], UNIVERSE)


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://s279-en.ogame.gameforge.com/game/index.php?page=ingame", True),
        ("https://lobby.ogame.gameforge.com/en_GB/hub", False),
        ("https://s100-en.ogame.gameforge.com/game/index.php", False),
        ("about:blank", False),
    ],
)
def test_is_in_game_url(url, expected):
    assert is_in_game_url(url, UNIVERSE) is expected

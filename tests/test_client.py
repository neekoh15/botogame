import asyncio
import json
from typing import Any
from urllib.parse import parse_qs, urlparse

import pytest
from playwright.async_api import Error as PlaywrightError

from ogame_bot.game.client import (
    PageGameClient,
    build_url,
    encode_form,
    extract_new_token,
    is_success,
    is_token_invalid,
)
from ogame_bot.game.errors import GameActionError, GameError, PageNavigatedError, TokenError

BASE = "https://s1.example.com"
SECRET = "tok-SECRET-1"


def test_build_url_adds_cp_only_with_planet() -> None:
    query = {"page": "ingame", "component": "x", "asJson": 1}
    with_planet = parse_qs(urlparse(build_url(BASE + "/", query, 42)).query)
    without = parse_qs(urlparse(build_url(BASE, query, None)).query)
    assert with_planet["cp"] == ["42"] and with_planet["asJson"] == ["1"]
    assert "cp" not in without
    assert build_url(BASE + "/", query, None).startswith(BASE + "/game/index.php?")


def test_encode_form_carries_token_and_fields() -> None:
    parsed = parse_qs(encode_form({"technologyId": 1, "mode": 1}, "abc", None))
    assert parsed == {"technologyId": ["1"], "mode": ["1"], "token": ["abc"]}


@pytest.mark.parametrize(
    ("data", "ok"),
    [
        ({"success": True}, True),
        ({"status": "success", "newAjaxToken": "t"}, True),
        ({"resources": {}, "newAjaxToken": "t"}, True),
        ({"status": "failure", "errors": [{"message": "no"}]}, False),
        ({"success": False}, False),
        ({"success": True, "errors": [{"message": "no"}]}, False),
    ],
)
def test_is_success(data: dict[str, Any], ok: bool) -> None:
    assert is_success(data) is ok


def test_token_invalid_and_extraction() -> None:
    assert is_token_invalid({"errors": [{"message": "Invalid token"}]})
    assert not is_token_invalid({"errors": [{"message": "Not enough metal"}]})
    assert extract_new_token({"newAjaxToken": "n"}) == "n"
    assert extract_new_token({"newAjaxToken": ""}) is None


class FakePage:
    """`evaluate` answers the token read and fetches from scripted queues."""

    def __init__(self, tokens: list[str | None], responses: list[str]) -> None:
        self.tokens = tokens
        self.responses = responses
        self.fetches: list[dict[str, Any]] = []
        self.fetch_errors: list[Exception | None] = []  # consumed one per fetch; None = ok
        self.settled = 0

    async def wait_for_load_state(self, state: str, timeout: float = 0) -> None:
        self.settled += 1

    async def evaluate(self, script: str, arg: Any = None) -> Any:
        if arg is None:
            return self.tokens.pop(0)
        self.fetches.append(arg)
        if self.fetch_errors and (error := self.fetch_errors.pop(0)) is not None:
            raise error
        return {"status": 200, "url": arg["url"], "text": self.responses.pop(0)}


def _client(page: FakePage) -> PageGameClient:
    return PageGameClient(lambda: page, asyncio.Lock(), BASE)  # type: ignore[arg-type,return-value]


def _json(**kw: Any) -> str:
    return json.dumps(kw)


def test_success_stores_new_token_for_next_post() -> None:
    asyncio.run(_test_success_stores_new_token_for_next_post())


async def _test_success_stores_new_token_for_next_post() -> None:
    page = FakePage([SECRET], [_json(success=True, newAjaxToken="tok-2"), _json(success=True)])
    client = _client(page)
    first = await client.post_action("p", "c", "a", {"f": 1})
    await client.post_action("p", "c", "a", {"f": 1})
    assert first["success"] is True
    assert parse_qs(page.fetches[0]["body"])["token"] == [SECRET]
    assert parse_qs(page.fetches[1]["body"])["token"] == ["tok-2"]


def test_failure_raises_game_message() -> None:
    asyncio.run(_test_failure_raises_game_message())


async def _test_failure_raises_game_message() -> None:
    page = FakePage([SECRET], [_json(status="error", errors=[{"message": "Not enough metal"}])])
    with pytest.raises(GameActionError) as exc:
        await _client(page).post_action("p", "c", "a", {})
    assert exc.value.message == "Not enough metal"


def test_invalid_token_retries_once_with_reread_token() -> None:
    asyncio.run(_test_invalid_token_retries_once_with_reread_token())


async def _test_invalid_token_retries_once_with_reread_token() -> None:
    bad = _json(errors=[{"message": "Invalid token"}])
    page = FakePage([SECRET, "tok-fresh"], [bad, _json(success=True)])
    await _client(page).post_action("p", "c", "a", {})
    assert len(page.fetches) == 2
    assert parse_qs(page.fetches[1]["body"])["token"] == ["tok-fresh"]


def test_non_json_post_is_not_resent_but_rereads_token() -> None:
    page = FakePage([SECRET, "tok-fresh"], ["<html>login</html>"])
    client = _client(page)
    with pytest.raises(TokenError):
        asyncio.run(client.post_action("p", "c", "a", {}))
    assert len(page.fetches) == 1
    assert page.tokens == []


def test_non_json_get_is_retried_once() -> None:
    page = FakePage(["tok"], ["<html>login</html>", _json(foo=1)])
    assert asyncio.run(_client(page).get_json("p", "c", "a"))["foo"] == 1
    assert len(page.fetches) == 2


def test_second_token_failure_raises_without_leaking_token() -> None:
    asyncio.run(_test_second_token_failure_raises_without_leaking_token())


async def _test_second_token_failure_raises_without_leaking_token() -> None:
    bad = _json(errors=[{"message": "Invalid token"}])
    page = FakePage([SECRET, "t2"], [bad, bad])
    with pytest.raises(TokenError) as exc:
        await _client(page).post_action("p", "c", "a", {})
    assert len(page.fetches) == 2
    assert SECRET not in str(exc.value) and "t2" not in str(exc.value)


def test_get_json_sends_cp_and_html_rereads_token() -> None:
    asyncio.run(_test_get_json_sends_cp_and_html_rereads_token())


async def _test_get_json_sends_cp_and_html_rereads_token() -> None:
    page = FakePage(["after-nav"], [_json(foo=1), "<html/>"])
    client = _client(page)
    assert (await client.get_json("p", "c", "a", planet_id=7))["foo"] == 1
    assert "cp=7" in page.fetches[0]["url"]
    assert await client.get_html("supplies") == "<html/>"
    assert page.tokens == []


def test_missing_token_is_reread_before_post() -> None:
    page = FakePage(["tok-late"], [_json(success=True)])
    asyncio.run(_client(page).post_action("p", "c", "a", {}))
    assert parse_qs(page.fetches[0]["body"])["token"] == ["tok-late"]


def test_post_without_any_token_raises_token_error() -> None:
    page = FakePage([None, None, None], [])
    with pytest.raises(TokenError):
        asyncio.run(_client(page).post_action("p", "c", "a", {}))
    assert page.fetches == []


NAV_ERROR = PlaywrightError(
    "Page.evaluate: Execution context was destroyed, most likely because of a navigation"
)


def test_get_interrupted_by_navigation_is_retried_once_after_settling() -> None:
    page = FakePage(["tok-fresh"], [_json(foo=1)])
    page.fetch_errors = [NAV_ERROR]
    assert asyncio.run(_client(page).get_json("p", "c", "a"))["foo"] == 1
    assert len(page.fetches) == 2
    assert page.settled == 1
    assert page.tokens == []


def test_get_interrupted_twice_raises_game_error_not_playwright() -> None:
    page = FakePage(["t1", "t2"], [])
    page.fetch_errors = [NAV_ERROR, NAV_ERROR]
    with pytest.raises(GameError) as info:
        asyncio.run(_client(page).get_json("p", "c", "a"))
    assert isinstance(info.value, PageNavigatedError)


def test_post_interrupted_by_navigation_is_not_resent() -> None:
    page = FakePage([SECRET, "tok-fresh"], [])
    page.fetch_errors = [NAV_ERROR]
    with pytest.raises(PageNavigatedError, match="uncertain"):
        asyncio.run(_client(page).post_action("p", "c", "a", {}))
    assert len(page.fetches) == 1
    assert page.tokens == []


def test_other_playwright_errors_propagate_unchanged() -> None:
    page = FakePage(["tok"], [])
    page.fetch_errors = [PlaywrightError("Target page, context or browser has been closed")]
    with pytest.raises(PlaywrightError, match="has been closed"):
        asyncio.run(_client(page).get_json("p", "c", "a"))
    assert len(page.fetches) == 1

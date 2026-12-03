"""Tab hygiene of the lobby entry: failed entries leak nothing, relogin never closes user tabs."""

import asyncio

import pytest
from playwright.async_api import Error as PlaywrightError

from ogame_bot.gameforge import WrongUniverseError
from ogame_bot.session import SessionManager
from tests.fakes_session import GAME_URL, FakePage, setup_session


class _LobbyPage(FakePage):
    def __init__(self, context: "_LobbyContext") -> None:
        super().__init__("about:blank")
        self._context = context

    async def goto(self, url: str) -> None:
        self.url = url

    def get_by_role(self, *args, **kwargs):
        return self

    async def wait_for(self, timeout: int) -> None:
        return None

    async def click(self) -> None:
        self._context.opened_game = self._context.game_factory()


class _GamePage(FakePage):
    def __init__(self, url: str, ready: bool) -> None:
        super().__init__(url)
        self._ready = ready

    async def wait_for_selector(self, selector: str, timeout: int) -> None:
        if not self._ready:
            raise PlaywrightError("timeout")


class _NewPage:
    def __init__(self, context: "_LobbyContext") -> None:
        self._context = context

    async def __aenter__(self) -> "_NewPage":
        return self

    async def __aexit__(self, *exc) -> None:
        return None

    @property
    async def value(self) -> _GamePage:
        game = self._context.opened_game
        self._context.pages.append(game)
        return game


class _LobbyContext:
    def __init__(self, pages: list[FakePage], game_factory) -> None:
        self.pages = pages
        self.game_factory = game_factory
        self.opened_game: _GamePage | None = None
        self.lobby: _LobbyPage | None = None

    async def new_page(self) -> _LobbyPage:
        self.lobby = _LobbyPage(self)
        self.pages.append(self.lobby)
        return self.lobby

    def expect_page(self) -> _NewPage:
        return _NewPage(self)


async def _enter(manager: SessionManager, context: _LobbyContext) -> None:
    manager._context = context
    await manager._enter_via_lobby()


def test_failed_lobby_entry_closes_lobby_and_opened_game_tab(monkeypatch, tmp_path):
    manager, _, _ = setup_session(monkeypatch, tmp_path, [], listening=True)
    context = _LobbyContext([], lambda: _GamePage(GAME_URL, ready=False))

    with pytest.raises(PlaywrightError):
        asyncio.run(_enter(manager, context))

    assert context.lobby.closed
    assert context.opened_game.closed


def test_wrong_universe_closes_the_game_tab_too(monkeypatch, tmp_path):
    manager, _, _ = setup_session(monkeypatch, tmp_path, [], listening=True)
    context = _LobbyContext([], lambda: _GamePage("https://other.example/game", ready=True))

    with pytest.raises(WrongUniverseError):
        asyncio.run(_enter(manager, context))

    assert context.opened_game.closed


def _relogin(monkeypatch, tmp_path, user_tabs, bot_tab):
    """Start on `bot_tab` (adopted game tab), then relogin through the lobby."""
    manager, _, _ = setup_session(monkeypatch, tmp_path, [*user_tabs, bot_tab], listening=True)
    new_game = _GamePage(GAME_URL, ready=True)

    async def run() -> None:
        await manager.start()
        context = _LobbyContext(manager._context.pages, lambda: new_game)
        await _enter(manager, context)

    asyncio.run(run())
    return manager, new_game


def test_relogin_closes_previous_bot_game_tab_but_not_user_tabs(monkeypatch, tmp_path):
    user_tab = FakePage("https://example.com/")
    bot_tab = FakePage(GAME_URL)

    manager, new_game = _relogin(monkeypatch, tmp_path, [user_tab], bot_tab)

    assert bot_tab.closed
    assert not user_tab.closed
    assert not new_game.closed
    assert manager.page is new_game


def test_relogin_does_not_close_an_unrelated_fallback_tab(monkeypatch, tmp_path):
    user_tab = FakePage("https://example.com/")  # no game tab: the bot falls back to it

    manager, new_game = _relogin(monkeypatch, tmp_path, [], user_tab)

    assert not user_tab.closed
    assert manager.page is new_game

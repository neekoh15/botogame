"""SessionManager over CDP with fake Playwright objects: no real Chrome."""

import asyncio
from pathlib import Path

import pytest

from ogame_bot import chrome_launcher
from ogame_bot import session as session_module
from ogame_bot.config import settings_from_env
from ogame_bot.session import SessionManager

GAME_URL = "https://s279-en.ogame.gameforge.com/game/index.php?page=ingame"


class _Page:
    def __init__(self, url: str) -> None:
        self.url = url
        self.closed = False

    def is_closed(self) -> bool:
        return self.closed

    async def close(self) -> None:
        self.closed = True


class _Context:
    def __init__(self, pages: list[_Page]) -> None:
        self.pages = pages

    async def new_page(self) -> _Page:
        page = _Page("about:blank")
        self.pages.append(page)
        return page


class _Browser:
    def __init__(self, context: _Context) -> None:
        self.contexts = [context]
        self.closed = False

    def is_connected(self) -> bool:
        return True

    async def close(self) -> None:
        self.closed = True


class _Playwright:
    def __init__(self, browser: _Browser) -> None:
        self.browser = browser
        self.stopped = False
        self.endpoint = ""
        self.chromium = self

    async def connect_over_cdp(self, endpoint: str) -> _Browser:
        self.endpoint = endpoint
        return self.browser

    async def stop(self) -> None:
        self.stopped = True


def _setup(monkeypatch, tmp_path: Path, pages: list[_Page], listening: bool):
    fake = _Playwright(_Browser(_Context(pages)))

    class _Starter:
        async def start(self) -> _Playwright:
            return fake

    launched: list[list[str]] = []

    async def _ready(probe, **kwargs):
        return None

    monkeypatch.setattr(session_module, "async_playwright", lambda: _Starter())
    monkeypatch.setattr(chrome_launcher, "cdp_is_listening", lambda port, timeout=2.0: listening)
    monkeypatch.setattr(chrome_launcher, "resolve_chrome_path", lambda *a: Path("chrome.exe"))
    monkeypatch.setattr(chrome_launcher, "launch_detached", lambda args: launched.append(args))
    monkeypatch.setattr(chrome_launcher, "wait_until_listening", _ready)
    settings = settings_from_env({"OGAME_PROFILE_DIR": str(tmp_path / "profile")})
    return SessionManager(settings), fake, launched


def test_start_reuses_listening_chrome_and_in_universe_tab(monkeypatch, tmp_path):
    other = _Page("https://example.com/")
    game = _Page(GAME_URL)
    manager, _, launched = _setup(monkeypatch, tmp_path, [other, game], listening=True)
    asyncio.run(manager.start())
    assert launched == []
    assert manager.page is game
    assert not other.closed


def test_start_launches_detached_chrome_when_nothing_listens(monkeypatch, tmp_path):
    manager, fake, launched = _setup(monkeypatch, tmp_path, [], listening=False)
    asyncio.run(manager.start())
    assert len(launched) == 1
    assert f"--user-data-dir={tmp_path / 'profile'}" in launched[0]
    assert fake.endpoint == "http://127.0.0.1:9333"


def test_close_disconnects_without_closing_browser_or_tabs(monkeypatch, tmp_path):
    game = _Page(GAME_URL)
    manager, fake, _ = _setup(monkeypatch, tmp_path, [game], listening=True)

    async def run() -> None:
        await manager.start()
        await manager.close()

    asyncio.run(run())
    assert fake.stopped
    assert not fake.browser.closed
    assert not game.closed
    with pytest.raises(RuntimeError):
        _ = manager.page

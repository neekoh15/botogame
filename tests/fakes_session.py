"""Fake Playwright objects and the SessionManager setup shared by the session tests."""

from pathlib import Path

from ogame_bot import chrome_launcher
from ogame_bot import session as session_module
from ogame_bot.config import settings_from_env
from ogame_bot.session import SessionManager

GAME_URL = "https://s279-en.ogame.gameforge.com/game/index.php?page=ingame"


class FakePage:
    def __init__(self, url: str) -> None:
        self.url = url
        self.closed = False

    def is_closed(self) -> bool:
        return self.closed

    async def close(self) -> None:
        self.closed = True


class FakeContext:
    def __init__(self, pages: list[FakePage]) -> None:
        self.pages = pages

    async def new_page(self) -> FakePage:
        page = FakePage("about:blank")
        self.pages.append(page)
        return page


class FakeBrowser:
    def __init__(self, context: FakeContext) -> None:
        self.contexts = [context]
        self.closed = False

    def is_connected(self) -> bool:
        return True

    async def close(self) -> None:
        self.closed = True


class FakePlaywright:
    def __init__(self, browser: FakeBrowser) -> None:
        self.browser = browser
        self.stopped = False
        self.endpoint = ""
        self.chromium = self

    async def connect_over_cdp(self, endpoint: str) -> FakeBrowser:
        self.endpoint = endpoint
        return self.browser

    async def stop(self) -> None:
        self.stopped = True


def setup_session(monkeypatch, tmp_path: Path, pages: list[FakePage], listening: bool):
    fake = FakePlaywright(FakeBrowser(FakeContext(pages)))

    class _Starter:
        async def start(self) -> FakePlaywright:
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

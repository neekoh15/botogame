"""ensure_session(verify=True): a stale-looking page is reloaded, then re-login if it is dead."""

import asyncio
from pathlib import Path

import pytest
from playwright.async_api import Error as PlaywrightError

from ogame_bot.config import settings_from_env
from ogame_bot.session import SessionManager
from tests.fakes_session import GAME_URL, FakeBrowser, FakeContext, FakePage

LOBBY_URL = "https://lobby.ogame.gameforge.com/"


class _StalePage(FakePage):
    """Passes the DOM check until reloaded; the reload lands on `after_reload_url`."""

    def __init__(self, after_reload_url: str, reload_error: Exception | None = None) -> None:
        super().__init__(GAME_URL)
        self._after = after_reload_url
        self._error = reload_error
        self.reloads = 0

    async def reload(self, **kwargs) -> None:
        self.reloads += 1
        if self._error is not None:
            raise self._error
        self.url = self._after

    async def wait_for_selector(self, selector: str, **kwargs) -> None:
        return None

    async def query_selector(self, selector: str):
        return object()


def _manager(
    tmp_path: Path, page: FakePage, owned: bool = True
) -> tuple[SessionManager, list[int]]:
    manager = SessionManager(settings_from_env({"OGAME_PROFILE_DIR": str(tmp_path / "p")}))
    manager._browser = FakeBrowser(FakeContext([page]))
    manager._page = page
    if owned:
        manager._bot_pages.add(page)
    logins: list[int] = []

    async def _login() -> None:
        logins.append(1)

    manager._login = _login  # type: ignore[method-assign]
    return manager, logins


def test_stale_page_that_fails_after_reload_logs_in_again(tmp_path):
    page = _StalePage(after_reload_url=LOBBY_URL)
    manager, logins = _manager(tmp_path, page)
    asyncio.run(manager.ensure_session(verify=True))
    assert page.reloads == 1
    assert logins == [1]


def test_reload_that_stays_in_game_does_not_log_in(tmp_path):
    page = _StalePage(after_reload_url=GAME_URL)
    manager, logins = _manager(tmp_path, page)
    asyncio.run(manager.ensure_session(verify=True))
    assert page.reloads == 1
    assert logins == []


def test_cheap_check_does_not_reload(tmp_path):
    page = _StalePage(after_reload_url=LOBBY_URL)
    manager, logins = _manager(tmp_path, page)
    asyncio.run(manager.ensure_session())
    assert page.reloads == 0
    assert logins == []


def test_reload_error_logs_in_again(tmp_path):
    page = _StalePage(GAME_URL, reload_error=PlaywrightError("Not attached to an active page"))
    manager, logins = _manager(tmp_path, page)
    asyncio.run(manager.ensure_session(verify=True))
    assert page.reloads == 1
    assert logins == [1]


def test_login_error_after_failed_reload_propagates(tmp_path):
    page = _StalePage(GAME_URL, reload_error=PlaywrightError("Not attached to an active page"))
    manager, _ = _manager(tmp_path, page)

    async def _login() -> None:
        raise PlaywrightError("net::ERR_CONNECTION_REFUSED")

    manager._login = _login  # type: ignore[method-assign]
    with pytest.raises(PlaywrightError):
        asyncio.run(manager.ensure_session(verify=True))


def test_user_tab_is_never_reloaded(tmp_path):
    page = _StalePage(after_reload_url=LOBBY_URL)
    manager, _ = _manager(tmp_path, page, owned=False)
    asyncio.run(manager.ensure_session(verify=True))
    assert page.reloads == 0

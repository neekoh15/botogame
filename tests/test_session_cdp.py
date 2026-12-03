"""SessionManager over CDP with fake Playwright objects: no real Chrome."""

import asyncio

import pytest

from tests.fakes_session import GAME_URL, FakePage, setup_session


def test_start_reuses_listening_chrome_and_in_universe_tab(monkeypatch, tmp_path):
    other = FakePage("https://example.com/")
    game = FakePage(GAME_URL)
    manager, _, launched = setup_session(monkeypatch, tmp_path, [other, game], listening=True)
    asyncio.run(manager.start())
    assert launched == []
    assert manager.page is game
    assert not other.closed


def test_start_launches_detached_chrome_when_nothing_listens(monkeypatch, tmp_path):
    manager, fake, launched = setup_session(monkeypatch, tmp_path, [], listening=False)
    asyncio.run(manager.start())
    assert len(launched) == 1
    assert f"--user-data-dir={tmp_path / 'profile'}" in launched[0]
    assert fake.endpoint == "http://127.0.0.1:9333"


def test_close_disconnects_without_closing_browser_or_tabs(monkeypatch, tmp_path):
    game = FakePage(GAME_URL)
    manager, fake, _ = setup_session(monkeypatch, tmp_path, [game], listening=True)

    async def run() -> None:
        await manager.start()
        await manager.close()

    asyncio.run(run())
    assert fake.stopped
    assert not fake.browser.closed
    assert not game.closed
    with pytest.raises(RuntimeError):
        _ = manager.page

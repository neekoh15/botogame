import asyncio
import os
from pathlib import Path

import pytest

from ogame_bot import chrome_launcher as cl
from ogame_bot.config import ConfigError, settings_from_env


def test_resolve_prefers_override_and_fails_when_it_is_missing():
    override = Path("C:/custom/chrome.exe")
    assert cl.resolve_chrome_path(override, {}, exists=lambda p: True) == override
    with pytest.raises(cl.ChromeNotFoundError, match="OGAME_CHROME_PATH"):
        cl.resolve_chrome_path(override, {}, exists=lambda p: False)


def test_resolve_walks_standard_locations_in_order():
    env = {"ProgramFiles": "C:/PF", "ProgramFiles(x86)": "C:/PF86", "LOCALAPPDATA": "C:/LA"}
    wanted = Path("C:/PF86") / "Google" / "Chrome" / "Application" / "chrome.exe"
    assert cl.resolve_chrome_path(None, env, exists=lambda p: p == wanted) == wanted


def test_resolve_raises_clear_error_when_nothing_installed():
    with pytest.raises(cl.ChromeNotFoundError, match="OGAME_CHROME_PATH"):
        cl.resolve_chrome_path(None, {"ProgramFiles": "C:/PF"}, exists=lambda p: False)


def test_chrome_args_bind_loopback_and_use_only_the_given_profile():
    args = cl.build_chrome_args(Path("chrome.exe"), 9333, Path("prof"), headless=True)
    assert "--remote-debugging-port=9333" in args
    assert "--remote-debugging-address=127.0.0.1" in args
    assert f"--user-data-dir={Path('prof')}" in args
    assert "--headless=new" in args


def test_launch_detached_does_not_inherit_stdio_and_detaches():
    calls = []
    cl.launch_detached(["chrome.exe"], popen=lambda *a, **k: calls.append((a, k)))
    _, kwargs = calls[0]
    assert kwargs["close_fds"] is True
    assert kwargs["stdout"] is not None
    if os.name == "nt":
        assert kwargs["creationflags"] & cl.DETACHED_PROCESS


async def _no_sleep(_: float) -> None:
    return None


def test_wait_until_listening_returns_once_probe_succeeds():
    answers = iter([False, False, True])
    asyncio.run(cl.wait_until_listening(lambda: next(answers), sleep=_no_sleep))


def test_wait_until_listening_times_out_with_clear_error():
    ticks = iter(range(100))
    with pytest.raises(cl.ChromeStartError, match="puerto de depuracion"):
        asyncio.run(
            cl.wait_until_listening(
                lambda: False, timeout=3, sleep=_no_sleep, clock=lambda: float(next(ticks))
            )
        )


class _Page:
    def __init__(self, url: str, closed: bool = False) -> None:
        self.url = url
        self._closed = closed

    def is_closed(self) -> bool:
        return self._closed


def test_pick_game_page_prefers_in_universe_and_ignores_user_tabs():
    user = _Page("https://example.com/")
    closed_game = _Page("https://game/x", closed=True)
    game = _Page("https://game/y")

    def in_universe(url: str) -> bool:
        return url.startswith("https://game/")

    assert cl.pick_game_page([user, closed_game, game], in_universe) is game
    assert cl.pick_game_page([user], in_universe) is None


def test_cdp_port_is_validated():
    assert settings_from_env({"OGAME_CDP_PORT": "9444"}).cdp_port == 9444
    with pytest.raises(ConfigError, match="OGAME_CDP_PORT"):
        settings_from_env({"OGAME_CDP_PORT": "80"})

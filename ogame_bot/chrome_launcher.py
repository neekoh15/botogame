"""Chrome lifecycle helpers: find chrome.exe, launch it detached with remote debugging, wait for it.

Chrome must outlive the bot, so it is started as a detached process (never through Playwright's
launch) and the bot only connects to it over CDP. Everything here binds to 127.0.0.1 and uses the
bot's dedicated profile, never the user's default Chrome profile.
"""

import asyncio
import json
import os
import subprocess
import time
import urllib.error
import urllib.request
from collections.abc import Awaitable, Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

CDP_HOST = "127.0.0.1"
CDP_PROBE_TIMEOUT_SECONDS = 2.0
CDP_READY_TIMEOUT_SECONDS = 20.0
CDP_POLL_INTERVAL_SECONDS = 0.5
BLANK_URL = "about:blank"
# Windows process creation flags (subprocess exposes them only on Windows).
DETACHED_PROCESS = 0x00000008
CREATE_NEW_PROCESS_GROUP = 0x00000200
_CHROME_RELATIVE_PATH = Path("Google") / "Chrome" / "Application" / "chrome.exe"
_INSTALL_ROOT_VARIABLES = ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA")


class ChromeNotFoundError(RuntimeError):
    """No Chrome executable was found (override missing or no standard install)."""


class ChromeStartError(RuntimeError):
    """Chrome was launched (or expected) but its debugging endpoint never answered."""


def cdp_endpoint(port: int) -> str:
    return f"http://{CDP_HOST}:{port}"


def resolve_chrome_path(
    override: Path | None,
    env: Mapping[str, str],
    exists: Callable[[Path], bool] = Path.is_file,
) -> Path:
    """Chrome executable: the configured override, else the first standard install location."""
    if override is not None:
        if exists(override):
            return override
        raise ChromeNotFoundError(f"OGAME_CHROME_PATH no existe: {override}")
    candidates = [
        Path(env[name]) / _CHROME_RELATIVE_PATH for name in _INSTALL_ROOT_VARIABLES if env.get(name)
    ]
    for candidate in candidates:
        if exists(candidate):
            return candidate
    raise ChromeNotFoundError(
        "No se encontro Chrome en las ubicaciones estandar "
        f"({', '.join(str(c) for c in candidates) or 'sin variables de entorno'}). "
        "Define OGAME_CHROME_PATH con la ruta a chrome.exe."
    )


def build_chrome_args(
    chrome: Path, port: int, profile_dir: Path, headless: bool = False
) -> list[str]:
    """Command line for the dedicated bot Chrome (loopback-only debugging port)."""
    args = [
        str(chrome),
        f"--remote-debugging-port={port}",
        f"--remote-debugging-address={CDP_HOST}",
        f"--user-data-dir={profile_dir}",
        "--no-first-run",
        "--no-default-browser-check",
        "--start-maximized",
    ]
    if headless:
        args.append("--headless=new")
    args.append(BLANK_URL)
    return args


def cdp_is_listening(port: int, timeout: float = CDP_PROBE_TIMEOUT_SECONDS) -> bool:
    """True when a Chrome debugging endpoint answers on the loopback port."""
    url = f"{cdp_endpoint(port)}/json/version"
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:  # noqa: S310
            payload: Any = json.load(response)
    except (OSError, urllib.error.URLError, ValueError):
        return False
    return isinstance(payload, dict) and "webSocketDebuggerUrl" in payload


def launch_detached(
    args: Sequence[str],
    popen: Callable[..., Any] = subprocess.Popen,
) -> None:
    """Start Chrome as a detached process so it survives the bot (reload, crash, Ctrl+C)."""
    windows = os.name == "nt"
    popen(
        list(args),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        close_fds=True,
        creationflags=DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP if windows else 0,
        start_new_session=not windows,
    )


async def wait_until_listening(
    probe: Callable[[], bool],
    timeout: float = CDP_READY_TIMEOUT_SECONDS,
    interval: float = CDP_POLL_INTERVAL_SECONDS,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    clock: Callable[[], float] = time.monotonic,
) -> None:
    """Poll `probe` (in a thread) until it is true; raise ChromeStartError on timeout."""
    deadline = clock() + timeout
    while not await asyncio.to_thread(probe):
        if clock() >= deadline:
            raise ChromeStartError(
                f"Chrome no abrio el puerto de depuracion en {timeout:.0f}s. "
                "Cierra cualquier Chrome que use el perfil del bot y reintenta."
            )
        await sleep(interval)


def pick_game_page(pages: Sequence[Any], in_universe: Callable[[str], bool]) -> Any | None:
    """First open tab inside the universe, or None (other tabs are the user's, left alone)."""
    for page in pages:
        if not page.is_closed() and in_universe(page.url):
            return page
    return None

"""Browser session: Chrome over CDP, Gameforge token check, universe entry, relogin."""

import asyncio
import logging
import os
import re
from typing import Any

from playwright.async_api import (
    Browser,
    BrowserContext,
    Page,
    Playwright,
    async_playwright,
)
from playwright.async_api import (
    Error as PlaywrightError,
)

from ogame_bot import chrome_launcher, gameforge
from ogame_bot.config import Settings
from ogame_bot.gameforge import NotAuthenticatedError, WrongUniverseError

log = logging.getLogger(__name__)

BROWSER_CHANNEL = "chrome"  # used by scripts/init_profile.py
GAME_READY_TIMEOUT_MS = 60_000
LOBBY_BUTTON_TIMEOUT_MS = 30_000
API_TIMEOUT_MS = 20_000
RELOAD_READY_TIMEOUT_MS = 15_000
BLANK_URL = chrome_launcher.BLANK_URL
REJECTED_TOKEN_STATUSES = (401, 403)


class GameforgeApiError(RuntimeError):
    """A Gameforge API call failed with an unexpected HTTP status (possibly transient)."""


class SessionManager:
    """Owns the CDP connection to Chrome and keeps the user inside the configured universe.

    Chrome runs on its own (detached, dedicated profile, loopback debugging port); the bot only
    connects to it and, on exit, only disconnects, so Chrome and the game tab stay open.

    The bot never handles credentials: the user logs in by hand once (scripts/init_profile.py)
    and the token cookie persists in the profile. Every page action and every relogin must run
    under `lock`.
    """

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self.lock = asyncio.Lock()
        self._playwright: Playwright | None = None
        self._browser: Browser | None = None
        self._context: BrowserContext | None = None
        self._page: Page | None = None
        self._bot_pages: set[Page] = set()
        """Game tabs the bot opened or adopted: the only ones it may close."""

    @property
    def page(self) -> Page:
        if self._page is None:
            raise RuntimeError("La sesion no esta iniciada: llama a start() primero")
        return self._page

    async def start(self) -> None:
        """Connect to the bot's Chrome, launching it detached first when nothing is listening."""
        self._playwright = await async_playwright().start()
        try:
            await self._connect()
        except BaseException:
            await self._playwright.stop()
            self._playwright = None
            raise

    async def _connect(self) -> None:
        """(Re)connect over CDP and pick the game tab if one is already in the universe."""
        playwright = self._playwright
        if playwright is None:
            raise RuntimeError("La sesion no esta iniciada: llama a start() primero")
        port = self._settings.cdp_port
        if not await asyncio.to_thread(chrome_launcher.cdp_is_listening, port):
            await self._launch_chrome()
        self._browser = await playwright.chromium.connect_over_cdp(
            chrome_launcher.cdp_endpoint(port)
        )
        self._context = self._browser.contexts[0]
        pages = self._context.pages
        game_page = chrome_launcher.pick_game_page(pages, self._in_universe)
        if game_page is not None:
            self._page = game_page
            self._bot_pages.add(game_page)
        else:
            self._page = pages[0] if pages else await self._context.new_page()

    async def _launch_chrome(self) -> None:
        settings = self._settings
        chrome = chrome_launcher.resolve_chrome_path(settings.chrome_path, os.environ)
        settings.profile_dir.mkdir(parents=True, exist_ok=True)
        log.info("Chrome no esta abierto: lanzandolo con el perfil %s", settings.profile_dir)
        chrome_launcher.launch_detached(
            chrome_launcher.build_chrome_args(
                chrome, settings.cdp_port, settings.profile_dir, settings.headless
            )
        )
        await chrome_launcher.wait_until_listening(
            lambda: chrome_launcher.cdp_is_listening(settings.cdp_port)
        )

    def _in_universe(self, url: str) -> bool:
        return gameforge.is_in_game_url(url, self._settings.universe)

    def _is_connected(self) -> bool:
        return self._browser is not None and self._browser.is_connected()

    async def ensure_session(self, verify: bool = False) -> Page:
        """Return a page inside the universe, logging in again if the session dropped.

        By default the check is cheap (no navigation). With `verify=True` (recovery after a
        failed request) the stale DOM is not trusted: the bot's tab is reloaded first, so a
        server-side session that died (e.g. after the daily restart) is detected."""
        async with self.lock:
            if not self._is_connected():
                log.warning("Chrome desconectado, reconectando por CDP")
                await self._connect()
            reloaded = await self._reload_game_page() if verify else True
            if reloaded and await self.is_in_game():
                return self.page
            log.warning("Sesion fuera del juego, reconectando a %s", self._settings.universe.label)
            await self._login()
            return self.page

    async def _reload_game_page(self) -> bool:
        """Reload the bot's own game tab; False if the reload failed (detached, timeout, ...).

        A failed reload counts as not in game, so the caller logs in again (errors from the
        login itself still propagate). Tabs the bot does not own are never navigated."""
        page = self._page
        if page is None or page.is_closed() or page not in self._bot_pages:
            return True
        try:
            await page.reload(wait_until="domcontentloaded", timeout=GAME_READY_TIMEOUT_MS)
        except PlaywrightError as error:
            log.warning(
                "No se pudo recargar la pestana del juego (%s): reingresando", type(error).__name__
            )
            return False
        try:
            await page.wait_for_selector(
                gameforge.PLAYER_NAME_SELECTOR, timeout=RELOAD_READY_TIMEOUT_MS
            )
        except PlaywrightError:  # no player name after the reload: is_in_game decides (login)
            log.info("Sin #playerName tras recargar la pestana del juego")
        return True

    async def is_in_game(self) -> bool:
        """Check the current page without navigating: universe host and #playerName present."""
        page = self._page
        if page is None or page.is_closed() or not self._is_connected():
            return False
        if not self._in_universe(page.url):
            return False
        try:
            return await page.query_selector(gameforge.PLAYER_NAME_SELECTOR) is not None
        except PlaywrightError:
            return False

    async def close(self) -> None:
        """Drop the CDP connection and stop Playwright; Chrome and its tabs stay open."""
        playwright = self._playwright
        self._browser = self._context = self._playwright = self._page = None
        if playwright is not None:
            # Stopping the driver disconnects without closing the browser (no Browser.close()).
            await playwright.stop()

    def _context_or_raise(self) -> BrowserContext:
        if self._context is None:
            raise RuntimeError("La sesion no esta iniciada: llama a start() primero")
        return self._context

    async def _read_token(self) -> str:
        cookies = await self._context_or_raise().cookies()
        token = gameforge.extract_token(cookies)
        if token is None:
            raise NotAuthenticatedError(
                f"No hay sesion de Gameforge ({gameforge.TOKEN_COOKIE_NAME} ausente o vencida). "
                "Ejecuta: uv run python -m scripts.init_profile"
            )
        return token

    async def _login(self) -> None:
        token = await self._read_token()
        await self._check_account(token)
        await self._enter_via_lobby()
        log.info("Dentro del universo %s", self._settings.universe.label)

    async def _api_get_json(self, url: str, token: str) -> Any:
        response = await self._context_or_raise().request.get(
            url, headers=gameforge.bearer_headers(token), timeout=API_TIMEOUT_MS
        )
        if response.status in REJECTED_TOKEN_STATUSES:
            raise NotAuthenticatedError(
                f"Gameforge rechazo el token (HTTP {response.status}). "
                "Ejecuta: uv run python -m scripts.init_profile"
            )
        if not response.ok:
            raise GameforgeApiError(f"HTTP {response.status} en {gameforge.strip_query(url)}")
        return await response.json()

    async def _check_account(self, token: str) -> None:
        """Validate the token and that the user has an account in the configured universe."""
        accounts = await self._api_get_json(gameforge.ACCOUNTS_URL, token)
        gameforge.select_account(accounts, self._settings.universe)

    async def _enter_via_lobby(self) -> None:
        context = self._context_or_raise()
        lobby_page = await context.new_page()
        game_page: Page | None = None
        try:
            await lobby_page.goto(gameforge.lobby_url(self._settings.lobby_lang))
            button = lobby_page.get_by_role(
                "button", name=re.compile(gameforge.LAST_PLAYED_BUTTON_PATTERN)
            )
            await button.wait_for(timeout=LOBBY_BUTTON_TIMEOUT_MS)
            async with context.expect_page() as new_page:
                await button.click()
            game_page = await new_page.value
            await self._wait_in_game(game_page)
        except BaseException:
            await self._close_quietly(lobby_page)
            if game_page is not None:
                await self._close_quietly(game_page)
            raise
        await self._adopt_game_page(game_page, lobby_page)

    @staticmethod
    async def _close_quietly(page: Page) -> None:
        if page.is_closed():
            return
        try:
            await page.close()
        except PlaywrightError as error:
            log.debug("No se pudo cerrar la pestana (%s)", type(error).__name__)

    async def _adopt_game_page(self, game_page: Page, lobby_page: Page) -> None:
        """Work on game_page; close the lobby, the previous game tab if the bot owned it and
        blank tabs, never the user's."""
        previous = self._page
        await self._close_quietly(lobby_page)
        if previous is not None and previous is not game_page:
            if previous in self._bot_pages or previous.url == BLANK_URL:
                await self._close_quietly(previous)
            self._bot_pages.discard(previous)
        self._bot_pages.add(game_page)
        self._page = game_page

    async def _wait_in_game(self, page: Page) -> None:
        await page.wait_for_selector(gameforge.PLAYER_NAME_SELECTOR, timeout=GAME_READY_TIMEOUT_MS)
        if not gameforge.is_in_game_url(page.url, self._settings.universe):
            raise WrongUniverseError(
                f"El lobby abrio {gameforge.strip_query(page.url)} en vez de "
                f"{self._settings.universe.label}. Entra a {self._settings.universe.label} "
                'una vez a mano para que quede como "Last played" y reintenta.'
            )

"""Browser session: persistent Chrome profile, Gameforge token check, universe entry, relogin."""

import asyncio
import logging
from typing import Any

from playwright.async_api import (
    BrowserContext,
    Page,
    Playwright,
    async_playwright,
)
from playwright.async_api import (
    Error as PlaywrightError,
)

from ogame_bot import gameforge
from ogame_bot.config import Settings
from ogame_bot.gameforge import AccountNotFoundError, NotAuthenticatedError

log = logging.getLogger(__name__)

BROWSER_CHANNEL = "chrome"
GAME_READY_TIMEOUT_MS = 60_000
LOBBY_JOIN_TIMEOUT_MS = 30_000
API_TIMEOUT_MS = 20_000
REJECTED_TOKEN_STATUSES = (401, 403)


class LoginLinkError(RuntimeError):
    """The Gameforge API flow could not produce a game URL."""


class SessionManager:
    """Owns the browser context and keeps the user inside the configured universe.

    The bot never handles credentials: the user logs in by hand once (scripts/init_profile.py)
    and the token cookie persists in the profile. Every page action and every relogin must run
    under `lock`.
    """

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self.lock = asyncio.Lock()
        self._playwright: Playwright | None = None
        self._context: BrowserContext | None = None
        self._page: Page | None = None

    @property
    def page(self) -> Page:
        if self._page is None:
            raise RuntimeError("La sesion no esta iniciada: llama a start() primero")
        return self._page

    async def start(self) -> None:
        """Launch Chrome with the persistent profile."""
        self._playwright = await async_playwright().start()
        try:
            self._context = await self._playwright.chromium.launch_persistent_context(
                str(self._settings.profile_dir),
                channel=BROWSER_CHANNEL,
                headless=self._settings.headless,
                args=["--start-maximized"],
                no_viewport=True,
            )
        except BaseException:
            await self._playwright.stop()
            self._playwright = None
            raise
        pages = self._context.pages
        self._page = pages[0] if pages else await self._context.new_page()

    async def ensure_session(self) -> Page:
        """Return a page inside the universe, logging in again if the session dropped."""
        async with self.lock:
            if await self.is_in_game():
                return self.page
            log.warning("Sesion fuera del juego, reconectando a %s", self._settings.universe.label)
            await self._login()
            return self.page

    async def is_in_game(self) -> bool:
        """Check the current page without navigating: universe host and #playerName present."""
        page = self._page
        if page is None or page.is_closed():
            return False
        if not gameforge.is_in_game_url(page.url, self._settings.universe):
            return False
        try:
            return await page.query_selector(gameforge.PLAYER_NAME_SELECTOR) is not None
        except PlaywrightError:
            return False

    async def close(self) -> None:
        """Close the browser and stop Playwright."""
        context, playwright = self._context, self._playwright
        self._context = self._playwright = self._page = None
        try:
            if context is not None:
                await context.close()
        finally:
            if playwright is not None:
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
        try:
            await self._enter_via_api(token)
        except AccountNotFoundError:
            raise
        except (LoginLinkError, PlaywrightError) as error:
            log.warning("Flujo por API fallo (%s); usando el lobby", type(error).__name__)
            await self._enter_via_lobby()
        log.info("Dentro del universo %s", self._settings.universe.label)

    async def _api_get_json(
        self, url: str, token: str, params: dict[str, str] | None = None
    ) -> Any:
        response = await self._context_or_raise().request.get(
            url,
            headers=gameforge.bearer_headers(token),
            params=params,
            timeout=API_TIMEOUT_MS,
        )
        if response.status in REJECTED_TOKEN_STATUSES:
            raise NotAuthenticatedError(
                f"Gameforge rechazo el token (HTTP {response.status}). "
                "Ejecuta: uv run python -m scripts.init_profile"
            )
        if not response.ok:
            raise LoginLinkError(f"HTTP {response.status} en {gameforge.strip_query(url)}")
        return await response.json()

    async def _enter_via_api(self, token: str) -> None:
        universe = self._settings.universe
        accounts = await self._api_get_json(gameforge.ACCOUNTS_URL, token)
        account = gameforge.select_account(accounts, universe)
        link = await self._api_get_json(
            gameforge.LOGIN_LINK_URL, token, gameforge.login_link_params(account["id"], universe)
        )
        game_url = link.get("url") if isinstance(link, dict) else None
        if not game_url:
            raise LoginLinkError("La respuesta de loginLink no trae url")
        await self.page.goto(game_url)
        await self._wait_in_game(self.page)

    async def _enter_via_lobby(self) -> None:
        context = self._context_or_raise()
        lobby_page = await context.new_page()
        try:
            await lobby_page.goto(gameforge.lobby_url(self._settings.lobby_lang))
            await lobby_page.wait_for_selector(
                gameforge.LOBBY_JOIN_SELECTOR, timeout=LOBBY_JOIN_TIMEOUT_MS
            )
            async with context.expect_page() as new_page:
                await lobby_page.click(gameforge.LOBBY_JOIN_SELECTOR)
            game_page = await new_page.value
            await self._wait_in_game(game_page)
        except BaseException:
            await self._close_quietly(lobby_page)
            raise
        await self._replace_page(game_page)

    @staticmethod
    async def _close_quietly(page: Page) -> None:
        if page.is_closed():
            return
        try:
            await page.close()
        except PlaywrightError as error:
            log.debug("No se pudo cerrar la pestana (%s)", type(error).__name__)

    async def _replace_page(self, game_page: Page) -> None:
        """Make game_page the working page and close every other tab."""
        for other in self._context_or_raise().pages:
            if other is not game_page and not other.is_closed():
                await other.close()
        self._page = game_page

    async def _wait_in_game(self, page: Page) -> None:
        await page.wait_for_selector(gameforge.PLAYER_NAME_SELECTOR, timeout=GAME_READY_TIMEOUT_MS)
        if not gameforge.is_in_game_url(page.url, self._settings.universe):
            raise LoginLinkError(
                f"Se entro a {gameforge.strip_query(page.url)} "
                f"en vez del universo {self._settings.universe.label}"
            )

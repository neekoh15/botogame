# core/session_manager.py
import asyncio
import os
from pathlib import Path
from playwright.async_api import async_playwright


class SessionManager:
    def __init__(
        self,
        user_data_dir: str | None = None,
        login_url: str = "https://lobby.ogame.gameforge.com/es_ES/hub",
        base_url: str = "https://s266-es.ogame.gameforge.com/game/index.php?page=ingame&component=overview",
        max_retries: int = 5,
    ):
        """
        Manager para la sesión de OGame.
        
        Args:
            user_data_dir: Ruta al perfil de navegador persistente.
                           Por defecto: C:/Users/<usuario>/playwright-profile
            login_url: URL del lobby de OGame.
            max_retries: Reintentos de login antes de fallar.
        """
        if user_data_dir is None:
            default_profile = Path.home() / "playwright-profile"
            self.user_data_dir = str(default_profile)
        else:
            self.user_data_dir = user_data_dir

        self.login_url = login_url
        self.base_url = base_url
        self.max_retries = max_retries

        self.playwright = None
        self.context = None
        self.page = None

    async def start_browser(self, headless: bool = False):
        """Lanza navegador persistente con perfil guardado."""
        self.playwright = await async_playwright().start()
        self.context = await self.playwright.chromium.launch_persistent_context(
            self.user_data_dir,
            headless=headless,
            channel="chrome",
            args=["--start-maximized"],
            no_viewport=True
        )
        # Asegurar al menos una página abierta
        if not self.context.pages:
            self.page = await self.context.new_page()
        else:
            self.page = self.context.pages[0]
        return self.page

    async def is_logged_in(self, page):
        """Detecta si hay sesión activa buscando playerName."""
        try:
            await page.goto(self.base_url)
            await page.wait_for_selector('//*[@id="playerName"]', timeout=5000)
            return True
        except:
            return False

    async def login(self):
        """Hace login desde el lobby, con reintentos si falla."""
        retries = 0
        while retries < self.max_retries:
            try:
                # Cerrar todas salvo 1
                while len(self.context.pages) > 1:
                    page = self.context.pages[-1]
                    try:
                        await page.close()
                    except:
                        pass

                if len(self.context.pages) == 0:
                    init_page = await self.context.new_page()
                else:
                    init_page = self.context.pages[0]

                await init_page.goto(self.login_url)

                # Join Game
                await init_page.wait_for_selector('//*[@id="joinGame"]/button')
                async with self.context.expect_page() as new_page_info:
                    await init_page.click('//*[@id="joinGame"]/button', delay=74)

                game_page = await new_page_info.value
                await game_page.wait_for_selector('//*[@id="playerName"]', timeout=60000)
                print("✅ Logeado correctamente")

                self.page = game_page
                return self.page

            except Exception as e:
                retries += 1
                print(f"❌ Fallo login ({retries}/{self.max_retries}): {e}")
                await asyncio.sleep(1)

        raise RuntimeError("No se pudo iniciar sesión tras varios intentos")

    async def ensure_session(self):
        """Garantiza que la sesión está activa, reloguea si es necesario."""
        if self.page is None or not await self.is_logged_in(self.page):
            print("⚠️ Sesión caída, relogin...")
            self.page = await self.login()
        print('✅ La sesión sigue activa')
        return self.page

    async def close(self):
        """Cierra navegador y Playwright."""
        if self.context:
            await self.context.close()
        if self.playwright:
            await self.playwright.stop()

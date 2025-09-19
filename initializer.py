import asyncio
from playwright.async_api import async_playwright

USER_DATA_DIR = r"C:\Users\neeko\playwright-profile"
TARGET_URL = "https://lobby.ogame.gameforge.com/es_ES/hub"

async def main():
    async with async_playwright() as p:
        # Lanza Chrome con perfil persistente
        browser = await p.chromium.launch_persistent_context(
            USER_DATA_DIR,
            headless=False,
            channel="chrome",
            args=["--start-maximized"]
        )

        # Abre la primera pestaña
        page = browser.pages[0] if browser.pages else await browser.new_page()
        await page.goto(TARGET_URL)

        print("🌐 Ventana abierta.")
        print("👉 Iniciá sesión manualmente y configurá lo necesario.")
        print("❗ No cierres este script hasta que termines, así guarda las cookies.")

        # Mantener abierto hasta que cierres la ventana
        await browser.wait_for_event("close")

asyncio.run(main())

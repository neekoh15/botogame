"""Open Chrome on the Gameforge lobby so the user logs in by hand and the profile keeps the cookies.

Close the Chrome window when done; the script then reports whether the session token is present.
Run from the repo root: uv run python -m scripts.init_profile
"""

import asyncio
from pathlib import Path

from playwright.async_api import async_playwright

from ogame_bot import gameforge
from ogame_bot.config import load_settings
from ogame_bot.session import BROWSER_CHANNEL


async def main() -> int:
    settings = load_settings()
    settings.profile_dir.mkdir(parents=True, exist_ok=True)
    print(f"Perfil: {settings.profile_dir}")
    print("Se abre Chrome en el lobby: inicia sesion a mano y luego CIERRA la ventana.")

    async with async_playwright() as playwright:
        context = await playwright.chromium.launch_persistent_context(
            str(settings.profile_dir),
            channel=BROWSER_CHANNEL,
            headless=False,
            no_viewport=True,
        )
        closed = asyncio.Event()
        context.on("close", lambda _: closed.set())
        page = context.pages[0] if context.pages else await context.new_page()
        await page.goto(gameforge.lobby_url(settings.lobby_lang))
        await closed.wait()

    return await _check_token(settings.profile_dir)


async def _check_token(profile_dir: Path) -> int:
    # The window is closed, so reopen headless only to read the cookies saved in the profile.
    async with async_playwright() as playwright:
        context = await playwright.chromium.launch_persistent_context(
            str(profile_dir), channel=BROWSER_CHANNEL, headless=True
        )
        try:
            token = gameforge.extract_token(await context.cookies())
        finally:
            await context.close()
    if token is None:
        print(f"No se encontro {gameforge.TOKEN_COOKIE_NAME}: la sesion NO quedo guardada.")
        return 1
    print(f"Sesion guardada: {gameforge.TOKEN_COOKIE_NAME} presente.")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))

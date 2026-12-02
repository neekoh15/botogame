import asyncio
import re
import threading
import random
from playwright.async_api import async_playwright

from telegram_alerts import run_bot, send_alert
from telegram.ext import Application


USER_DATA_DIR = r"C:\Users\neeko\playwright-profile"
TARGET_URL = "https://lobby.ogame.gameforge.com/es_ES/hub"
PRINCIPAL_PLANET = "https://s266-es.ogame.gameforge.com/game/index.php?page=ingame&component=overview&cp=33648495"

attack_xpath = '//*[@id="attack_alert"]'
attack_html = '''<div id="attack_alert" class="tooltip eventToggle soon" data-tooltip-title="¡Ataque!">
        <a href="https://s266-es.ogame.gameforge.com/game/index.php?page=componentOnly&amp;component=eventList" class=" tooltipHTML js_hideTipOnMobile"></a>
            </div>'''

# -------------------------------
# UTILIDADES DE SESIÓN
# -------------------------------

async def is_logged_in(page):
    """Devuelve True si estamos logueados (detecta playerName en la UI)."""
    try:
        await page.wait_for_selector('//*[@id="playerName"]', timeout=5000)
        return True
    except:
        return False


async def log_in(browser):
    """Cierra todas las pestañas menos una, abre el lobby y loguea."""

    max_retries = 5
    current_retries = 0

    while current_retries < max_retries:
        try:
            # Cerrar todas menos una
            while len(browser.pages) > 1:
                page = browser.pages[-1]
                try:
                    await page.close()
                except:
                    pass

            # Si no hay páginas abiertas, crear una
            if len(browser.pages) == 0:
                init_page = await browser.new_page()
            else:
                init_page = browser.pages[0]

            await init_page.goto(TARGET_URL)

            # Click en "Join Game"
            await init_page.wait_for_selector('//*[@id="joinGame"]/button')
            async with browser.expect_page() as new_page_info:
                await init_page.click('//*[@id="joinGame"]/button', delay=74)

            game_page = await new_page_info.value
            await game_page.wait_for_selector('//*[@id="playerName"]', timeout=60000)
            print("✅ Logeado correctamente, perfil detectado")

            # Ir al planeta principal
            await game_page.goto(PRINCIPAL_PLANET)
            print("🚀 En planeta principal")

            current_retries = 0

            return game_page
        
        except Exception as e:
            current_retries += 1
            print(f'Fallo el inicio de sesion ({current_retries}/{max_retries}), intentando nuevamente en 1 segundo')
            await asyncio.sleep(1)

    print('Han fracasado todos los intentos por volver a logear. Cerrando aplicación')
    # TODO: Notificar por mail o algún otro medio que el bot fallo


async def ensure_logged_in(browser, page):
    """Asegura que estamos logueados; si no, relogea desde cero."""
    if page is None or not await is_logged_in(page):
        print("⚠️ Sesión no válida, iniciando login...")
        return await log_in(browser)
    return page


# -------------------------------
# EXPEDICIONES
# -------------------------------

async def send_expeditions(page, available):
    # Ir al planeta de expediciones
    await page.goto(PRINCIPAL_PLANET)
    fleet_page_xpath = '//*[@id="menuTable"]/li[9]/a'
    await page.click(fleet_page_xpath)
    await page.wait_for_load_state("domcontentloaded")

    fleet = {
        'cargueras': ('//*[@id="civil"]/li[2]/input', 600),
        'pathfinder': ('//*[@id="military"]/li[10]/input', 1),
        'sonda': ('//*[@id="civil"]/li[5]/input', 1),
        'reaper': ('//*[@id="military"]/li[9]/input', 1)
    }

    for i in range(available):
        print(f"--- Expedición {i+1} de {available} ---")
        for ship, (xpath, qty) in fleet.items():
            try:
                input_el = await page.query_selector(xpath)
                if input_el:
                    await input_el.fill(str(qty))
                    print(f"   + {qty} {ship} cargadas")
            except Exception as e:
                print(f"   ❌ Error cargando {ship}: {e}")
            await asyncio.sleep(0.150)

        # Continuar
        await page.click('//*[@id="continueToFleet2"]/span', delay=120)
        await page.wait_for_load_state("domcontentloaded")
        await asyncio.sleep(1)

        # Destino = 16
        await page.fill('//*[@id="position"]', "")
        await page.type('//*[@id="position"]', "16")
        await asyncio.sleep(1)

        # Botón expedición
        expedition_btn = await page.wait_for_selector('//*[@id="missionButton15"]', state="visible")
        await expedition_btn.wait_for_element_state("enabled")
        await expedition_btn.click(delay=120)
        await asyncio.sleep(1)

        # Enviar
        await page.click('//*[@id="sendFleet"]', delay=120)
        print(f"✅ Expedición {i+1} enviada")

        await asyncio.sleep(random.randint(5, 20))
        await page.click(fleet_page_xpath)
        await page.wait_for_load_state("domcontentloaded")

    print("✨ Todas las expediciones fueron enviadas")


async def check_for_expeditions(page):
    await page.click('//*[@id="menuTable"]/li[9]/a')
    await page.wait_for_load_state("domcontentloaded")

    exp_text = await page.text_content('//*[@id="slots"]/div[2]/span')
    print(f"Expediciones detectadas: {exp_text}")

    match = re.search(r"(\d+)/(\d+)", exp_text)
    if not match:
        print("❌ No se pudo leer la cantidad de expediciones.")
        return

    used, total = map(int, match.groups())
    available = total - used
    print(f"Usadas: {used}, Totales: {total}")

    if available > 0:
        print(f'🚀 Enviando {available} expediciones')
        await send_expeditions(page, available)
    else:
        print("⚠️ No hay espacios de expedición disponibles.")


# -------------------------------
# ATAQUES (stub)
# -------------------------------

async def check_for_attacks(page):

    # Deshabilitado
    return False

    try:
        element = await page.query_selector(attack_xpath)
        if element:
            print("⚠️ Ataque detectado")
            return True
        else:
            print("✅ Sin ataques detectados")
            return False
    except Exception as e:
        print(f"❌ Error comprobando ataques: {e}")
        return False


async def handle_attacks(page):
    await send_alert('Arriba, te estan atacando!')


# -------------------------------
# LOOP PRINCIPAL
# -------------------------------

async def run_checks(browser):
    game_page = None
    short_waits = random.randint(3, 7)
    total_waits = 0

    while True:
        
        try:
            # Confirmar sesión antes de cada ciclo
            game_page = await ensure_logged_in(browser, game_page)

            print('Marcando actividad en planeta principal')
            await game_page.goto('https://s266-es.ogame.gameforge.com/game/index.php?page=ingame&component=messages&cp=33644408') # pyright: ignore[reportOptionalMemberAccess]
            await game_page.wait_for_load_state("domcontentloaded") # pyright: ignore[reportOptionalMemberAccess]

            await asyncio.sleep(1)

            print('Marcando actividad en planeta de expediciones')
            await game_page.goto(PRINCIPAL_PLANET)

            # Ejecutar checks
            if await check_for_attacks(game_page):
                await handle_attacks(game_page)
            else:
                await check_for_expeditions(game_page)

        except Exception as e:
            print(f'Ha fallado algún chequeo, volviendo a iniciar sesion para resetear.\nError: {e}')
            game_page = await log_in(browser)

        total_waits += 1

        if total_waits < short_waits:
            wait_time = random.randint(60, 360)
            print(f"⏳ Esperando {wait_time} segundos antes del próximo ciclo corto...")
        else:
            total_waits = 0
            short_waits = random.randint(3, 7)
            wait_time = random.randint(900, 1500)
            print(f"😴 Descanso largo de {wait_time//60} minutos")

        await asyncio.sleep(wait_time)


# -------------------------------
# MAIN
# -------------------------------

def start_bot():
    run_bot()  # Bloqueante → lo mandamos a un thread

async def main():

    # Lanzar el bot en un thread
    #bot_thread = threading.Thread(target=start_bot, daemon=True)
    #bot_thread.start()

    async with async_playwright() as p:
        browser = await p.chromium.launch_persistent_context(
            USER_DATA_DIR,
            headless=False,
            channel="chrome",
            args=["--start-maximized"]
        )
        await run_checks(browser)


if __name__ == "__main__":
    asyncio.run(main())

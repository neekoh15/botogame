import asyncio
import re
import random
from datetime import datetime, time
from playwright.async_api import async_playwright

USER_DATA_DIR = r"C:\Users\neeko\playwright-profile"
TARGET_URL = "https://lobby.ogame.gameforge.com/es_ES/hub"

# Variable global para controlar relogin diario
last_relogin_date = None

# -------------------------------
# FUNCIONES DE EXPEDICIONES
# -------------------------------

async def send_expeditions(page, available):
    # 1. Ir a la página de flota
    fleet_page_xpath = '//*[@id="menuTable"]/li[9]/a'
    await page.click(fleet_page_xpath)
    await page.wait_for_load_state("domcontentloaded")
    
    # Definición de flota
    fleet = {
        'cargueras': ('//*[@id="civil"]/li[2]/input', 400),
        'destro': ('//*[@id="military"]/li[7]/input', 1),
        'pathfinder': ('//*[@id="military"]/li[10]/input', 1),
        'sonda': ('//*[@id="civil"]/li[5]/input', 1),
    }

    # 3. Enviar expediciones
    for i in range(available):
        print(f"--- Expedición {i+1} de {available} ---")

        # Llenar inputs de la flota
        for ship, (xpath, qty) in fleet.items():
            try:
                input_el = await page.query_selector(xpath)
                if input_el:
                    await input_el.fill(str(qty))
                    print(f"   + {qty} {ship} cargadas")
                else:
                    print(f"   ⚠️ No encontré input para {ship}")
            except Exception as e:
                print(f"   ❌ Error cargando {ship}: {e}")

            await asyncio.sleep(0.150)

        # Botón CONTINUAR
        continue_xpath = '//*[@id="continueToFleet2"]/span'
        await page.click(continue_xpath, delay=120)
        await page.wait_for_load_state("domcontentloaded")
        await asyncio.sleep(1 + random.random())

        # Seleccionar destino (posición = 16)
        xpath_destino = '//*[@id="position"]'
        await page.fill(xpath_destino, "")
        await page.type(xpath_destino, "16")
        await asyncio.sleep(1 + random.random())

        # Esperar a que el botón de expedición esté disponible
        expedition_xpath = '//*[@id="missionButton15"]'
        button = await page.wait_for_selector(expedition_xpath, state="visible", timeout=10000)
        await button.wait_for_element_state("enabled")
        await button.click(delay=120)

        # Espero unos segundos a que recargue la pagina
        await asyncio.sleep(1 + random.random())

        send_xpath = '//*[@id="sendFleet"]'
        await page.click(send_xpath, delay=120)

        print(f"✅ Expedición {i+1} enviada")

        # Volver a la página de flota (Esperamos un random de 5 a 20 segundos)
        await asyncio.sleep(random.randint(5, 20))
        await page.click(fleet_page_xpath)
        await page.wait_for_load_state("domcontentloaded")

    print("✨ Todas las expediciones fueron enviadas")


async def is_logged_in(page):
    try:
        await page.wait_for_selector('//*[@id="playerName"]', timeout=5000)
        return True
    except:
        return False


async def check_for_expeditions(game_page):
    

    # 1. Ir al planeta principal
    await game_page.goto("https://s266-es.ogame.gameforge.com/game/index.php?page=ingame&component=overview&cp=33648495")
    await game_page.wait_for_load_state("domcontentloaded") 

    # 2. Ir a la página de flota
    fleet_page_xpath = '//*[@id="menuTable"]/li[9]/a'
    await game_page.click(fleet_page_xpath)
    await game_page.wait_for_load_state("domcontentloaded")

    # 3. Leer el contador de expediciones
    total_exp_element = '//*[@id="slots"]/div[2]/span'
    exp_text = await game_page.text_content(total_exp_element)
    print(f"Expediciones detectadas: {exp_text}")

    # Extraer números
    match = re.search(r"(\d+)/(\d+)", exp_text)
    if not match:
        print("❌ No se pudo leer la cantidad de expediciones.")
        return

    used, total = map(int, match.groups())
    print(f"Usadas: {used}, Totales: {total}")

    available = total - used
    if available <= 0:
        print("⚠️ No hay espacios de expedición disponibles.")
        return

    print(f'🚀 Enviando {available} expediciones')
    await send_expeditions(game_page, available)


async def check_for_attacks(game_page):
    # Por implementar
    return False

async def handle_attacks(game_page):
    pass
# -------------------------------
# LOGIN Y RELOGIN
# -------------------------------

async def log_in(browser, page):
    # Espera al botón "joinGame"
    await page.wait_for_selector('//*[@id="joinGame"]/button')

    # Detectar nueva pestaña al hacer click
    async with browser.expect_page() as new_page_info:
        await page.click('//*[@id="joinGame"]/button', delay=74)

    game_page = await new_page_info.value

    # Esperar a que aparezca el perfil del jugador
    await game_page.wait_for_selector('//*[@id="playerName"]', timeout=60000)
    print("✅ Logeado correctamente, perfil detectado")

    await asyncio.sleep(2)

    # Ir al planeta principal
    await game_page.goto(
        "https://s266-es.ogame.gameforge.com/game/index.php?page=ingame&component=overview&cp=33648495"
    )
    print("🚀 En planeta principal")

    return game_page


async def maybe_relogin(browser, game_page):
    global last_relogin_date
    now = datetime.now()
    cutoff = time(22, 0, 0)

    # Si es después de las 22:00 y no hemos relogueado hoy
    if now.time() >= cutoff and (last_relogin_date is None or last_relogin_date.date() != now.date()):
        print("🔄 Reinicio detectado, relogueando...")
        last_relogin_date = now

        # cerrar todas las pestañas abiertas
        for p in browser.pages:
            try:
                await p.close()
            except:
                pass

        init_page = await browser.new_page()
        await init_page.goto(TARGET_URL)
        return await log_in(browser, init_page)

    return game_page


# -------------------------------
# LOOP PRINCIPAL
# -------------------------------

async def run_checks(browser, game_page):
    short_waits = random.randint(3, 7)
    print('Cantidad de ciclos cortos de la iteracion: ', short_waits)
    total_waits = 0
    while True:
        # Manejar reinicio diario
        game_page = await maybe_relogin(browser, game_page)

        # Chequear ataques y expediciones
        attacks = await check_for_attacks(game_page)

        if attacks:
            await handle_attacks(game_page)
        else:
            await check_for_expeditions(game_page)

        # Espera aleatoria
        if total_waits < short_waits:
            total_waits += 1
            wait_time = random.randint(60, 360)
            print(f"⏳ Esperando {wait_time} segundos antes del próximo ciclo ({total_waits}/{short_waits})...")
        else:
            total_waits = 0
            wait_time = random.randint(900, 1500)
            print(f'Realizando un reinicio largo de ciclo de {wait_time//60} minutos')
        await asyncio.sleep(wait_time)


async def main():
    async with async_playwright() as p:
        browser = await p.chromium.launch_persistent_context(
            USER_DATA_DIR,
            headless=False,
            channel="chrome",
            args=["--start-maximized"]
        )

        init_page = browser.pages[0]
        await init_page.goto(TARGET_URL)

        game_page = await log_in(browser, init_page)

        await run_checks(browser, game_page)


if __name__ == "__main__":
    asyncio.run(main())

# ────────────────────────────────────────────────────────────────────────────
# OGame Bot v2 — Playwright · AsyncIO · POO
# ────────────────────────────────────────────────────────────────────────────
#
# Estructura de módulos en un solo archivo para copiar/pegar rápido.
# Si preferís multi‑archivo, usá los separadores `### FILE:` como guías.
#
# Requisitos (Python 3.10+):
#   pip install playwright httpx python-dotenv
#   playwright install
#
# .env (opcional):
#   USER_DATA_DIR=C:\\Users\\neeko\\playwright-profile
#   HEADLESS=false
#   CHROME_CHANNEL=chrome
#   TELEGRAM_TOKEN=123:ABC
#   TELEGRAM_CHAT_ID=111111111
#
# Ejecutar:
#   python ogame_bot_v2.py
#
# Notas:
# - Incluye expediciones y "descubrimientos" (discovery fleets).
# - Simula comportamiento humano con sleeps aleatorios y timings jitter.
# - Modular (POO) para mantener/expandir con facilidad.
#
# ────────────────────────────────────────────────────────────────────────────

import os
import re
import random
import asyncio
from dataclasses import dataclass, field
from typing import Optional, Dict, Tuple

import httpx
from dotenv import load_dotenv
from playwright.async_api import async_playwright, BrowserContext, Page

# ╔════════════════════════════════════════════════════════════════════════╗
# ║ CONFIGURACIÓN                                                         ║
# ╚════════════════════════════════════════════════════════════════════════╝

@dataclass
class Config:
    # URLs base
    TARGET_URL: str = "https://lobby.ogame.gameforge.com/es_ES/hub"
    MAIN_EXPEDITION_PLANET: str = (
        "https://s266-es.ogame.gameforge.com/game/index.php?page=ingame&component=overview&cp=33648495"
    )
    GALAXY_VIEW: str = (
        "https://s266-es.ogame.gameforge.com/game/index.php?page=ingame&component=galaxy"
    )
    FLEET_DISPATCH: str = (
        "https://s266-es.ogame.gameforge.com/game/index.php?page=ingame&component=fleetdispatch"
    )
    FLEET_MOVEMENTS: str = (
        "https://s266-es.ogame.gameforge.com/game/index.php?page=ingame&component=movement"
    )

    # Playwright
    USER_DATA_DIR: str = os.getenv("USER_DATA_DIR", r"C:\\Users\\neeko\\playwright-profile")
    HEADLESS: bool = os.getenv("HEADLESS", "false").lower() == "true"
    CHROME_CHANNEL: str = os.getenv("CHROME_CHANNEL", "chrome")

    # Telegram (opcional)
    TELEGRAM_TOKEN: Optional[str] = os.getenv("TELEGRAM_TOKEN")
    TELEGRAM_CHAT_ID: Optional[str] = os.getenv("TELEGRAM_CHAT_ID")

    # Timings
    SHORT_WAIT_RANGE: Tuple[int, int] = (60, 360)         # entre ciclos cortos
    LONG_WAIT_RANGE: Tuple[int, int] = (900, 1500)        # entre "descansos" largos
    SHORT_CYCLES_RANGE: Tuple[int, int] = (3, 7)          # cantidad de ciclos antes de descanso

    # Descubrimientos
    MAX_SYSTEM_HOPS: int = 10                             # cuántos sistemas avanzar cuando sobren slots

    # Composición de expediciones (ajustá a gusto)
    EXPEDITION_FLEET: Dict[str, int] = field(default_factory=lambda: {
        "cargueras": 600,   # civil li[2]/input
        "pathfinder": 1,    # military li[10]/input
        "sonda": 1,         # civil li[5]/input
        "reaper": 1         # military li[9]/input
    })

# Cargamos .env al importar
load_dotenv()
CFG = Config()


# ╔════════════════════════════════════════════════════════════════════════╗
# ║ SELECTORES / XPATHS                                                    ║
# ╚════════════════════════════════════════════════════════════════════════╝

class Sel:
    # Login / lobby
    JOIN_GAME_BTN = '//*[@id="joinGame"]/button'
    PLAYER_NAME = '//*[@id="playerName"]'

    # Menú → Flota
    MENU_FLEET = '//*[@id="menuTable"]/li[9]/a'

    # Fleet Dispatch inputs (de la versión 1; ajustar si UI cambia)
    SHIP_CARGUERAS = '//*[@id="civil"]/li[2]/input'
    SHIP_SONDA = '//*[@id="civil"]/li[5]/input'
    SHIP_REAPER = '//*[@id="military"]/li[9]/input'
    SHIP_PATHFINDER = '//*[@id="military"]/li[10]/input'

    CONTINUE_TO_FLEET2 = '//*[@id="continueToFleet2"]/span'
    POSITION_INPUT = '//*[@id="position"]'
    MISSION_EXPEDITION_BTN = '//*[@id="missionButton15"]'
    SEND_FLEET_BTN = '//*[@id="sendFleet"]'

    # Movement page (slots)
    EXP_SLOTS = '//*[@id="inhalt"]/div[3]/span[3]//span'   # contiene .current y .all
    FLEET_SLOTS = '//*[@id="inhalt"]/div[3]/span[2]//span' # contiene .current y .all

    # Ataque
    ATTACK_ICON = '//*[@id="attack_alert"]'

    # Galaxy
    DISCOVERIES_BTN = '//*[@id="discoverSystemBtn"]'
    NEXT_SYSTEM_BTN = '//*[@id="galaxyHeader"]/form/span[6]'


# ╔════════════════════════════════════════════════════════════════════════╗
# ║ UTILIDADES                                                             ║
# ╚════════════════════════════════════════════════════════════════════════╝

async def human_pause(a=0.15, b=0.35):
    """Pequeño sleep aleatorio para simular humanos."""
    await asyncio.sleep(random.uniform(a, b))


def pick_delay(a: int, b: int) -> int:
    return random.randint(a, b)


async def safe_click(page: Page, xpath: str, *, timeout: int = 15000, delay_ms: int = 80):
    el = await page.wait_for_selector(xpath, timeout=timeout)
    await el.click(delay=delay_ms)
    await human_pause()


async def safe_fill(page: Page, xpath: str, text: str, *, timeout: int = 15000):
    el = await page.wait_for_selector(xpath, timeout=timeout)
    await el.fill("")
    await human_pause()
    await el.type(text)
    await human_pause()


async def page_ready(page: Page):
    await page.wait_for_load_state("domcontentloaded")
    await human_pause(0.2, 0.6)


async def read_slot_counts(page: Page, base_xpath: str) -> Tuple[int, int]:
    """Lee nodos <span class="current">X</span> / <span class="all">Y</span>."""
    spans = await page.query_selector_all(base_xpath)
    current = total = 0
    for sp in spans:
        cls = (await sp.get_attribute("class")) or ""
        txt = (await sp.text_content()) or "0"
        if "current" in cls:
            current = int(re.findall(r"\d+", txt)[0]) if re.findall(r"\d+", txt) else 0
        elif "all" in cls:
            total = int(re.findall(r"\d+", txt)[0]) if re.findall(r"\d+", txt) else 0
    return current, total


# ╔════════════════════════════════════════════════════════════════════════╗
# ║ NOTIFICADOR (Telegram opcional)                                        ║
# ╚════════════════════════════════════════════════════════════════════════╝

class Notifier:
    def __init__(self, token: Optional[str], chat_id: Optional[str]):
        self.token = token
        self.chat_id = chat_id

    async def send(self, text: str):
        if not (self.token and self.chat_id):
            return
        url = f"https://api.telegram.org/bot{self.token}/sendMessage"
        async with httpx.AsyncClient(timeout=10) as client:
            try:
                await client.post(url, data={"chat_id": self.chat_id, "text": text})
            except Exception:
                pass


# ╔════════════════════════════════════════════════════════════════════════╗
# ║ SESSION MANAGER                                                         ║
# ╚════════════════════════════════════════════════════════════════════════╝

class SessionManager:
    def __init__(self, cfg: Config, notifier: Notifier):
        self.cfg = cfg
        self.notifier = notifier
        self.ctx: Optional[BrowserContext] = None
        self.page: Optional[Page] = None

    async def __aenter__(self):
        self.ctx = await self._launch()
        return self

    async def __aexit__(self, exc_type, exc, tb):
        if self.ctx:
            await self.ctx.close()

    async def _launch(self) -> BrowserContext:
        pw = await async_playwright().start()
        browser = await pw.chromium.launch_persistent_context(
            self.cfg.USER_DATA_DIR,
            headless=self.cfg.HEADLESS,
            channel=self.cfg.CHROME_CHANNEL,
            args=["--start-maximized"],
        )
        return browser

    async def ensure_logged_in(self) -> Page:
        if self.page and await self._is_logged_in(self.page):
            return self.page
        return await self._log_in()

    async def _is_logged_in(self, page: Page) -> bool:
        try:
            await page.wait_for_selector(Sel.PLAYER_NAME, timeout=5000)
            return True
        except Exception:
            return False

    async def _log_in(self) -> Page:
        assert self.ctx is not None

        max_retries = 5
        attempt = 0

        while attempt < max_retries:
            try:
                # Cerrar pestañas extra
                while len(self.ctx.pages) > 1:
                    try:
                        await self.ctx.pages[-1].close()
                    except Exception:
                        pass

                page = self.ctx.pages[0] if self.ctx.pages else await self.ctx.new_page()
                await page.goto(self.cfg.TARGET_URL)
                await page_ready(page)

                # Click "Join Game" y esperar nueva pestaña (el juego)
                async with self.ctx.expect_page() as new_page_info:
                    await safe_click(page, Sel.JOIN_GAME_BTN, timeout=30000)
                game_page = await new_page_info.value
                await page_ready(game_page)
                await game_page.wait_for_selector(Sel.PLAYER_NAME, timeout=60000)

                # Ir a planeta principal
                await game_page.goto(self.cfg.MAIN_EXPEDITION_PLANET)
                await page_ready(game_page)
                self.page = game_page
                print("✅ Logeado correctamente")
                return game_page
            except Exception as e:
                attempt += 1
                print(f"⚠️ Fallo login ({attempt}/{max_retries}): {e}")
                await asyncio.sleep(1 + attempt)

        print("❌ No se pudo iniciar sesión tras varios intentos.")
        await self.notifier.send("OGame Bot: no pudo iniciar sesión tras varios intentos.")
        # Último intento: devolver página básica para que el caller decida
        self.page = self.ctx.pages[0] if self.ctx and self.ctx.pages else None
        return self.page  # type: ignore


# ╔════════════════════════════════════════════════════════════════════════╗
# ║ FLEET MANAGER                                                          ║
# ╚════════════════════════════════════════════════════════════════════════╝

class FleetManager:
    def __init__(self, cfg: Config, page: Page):
        self.cfg = cfg
        self.page = page

    async def check_slots(self) -> Dict[str, int]:
        await self.page.goto(self.cfg.FLEET_MOVEMENTS)
        await page_ready(self.page)

        exp_current, exp_total = await read_slot_counts(self.page, Sel.EXP_SLOTS)
        fl_current, fl_total = await read_slot_counts(self.page, Sel.FLEET_SLOTS)

        expedition_free = max(exp_total - exp_current, 0)
        fleet_free = max(fl_total - fl_current, 0)

        print(f"🔎 Slots → Expediciones: {exp_current}/{exp_total} (libres {expedition_free}), "
              f"Flotas: {fl_current}/{fl_total} (libres {fleet_free})")

        return {
            "expedition_slots": expedition_free,
            "free_slots": fleet_free,
            "_exp_used": exp_current,
            "_exp_total": exp_total,
            "_fleet_used": fl_current,
            "_fleet_total": fl_total,
        }

    async def send_expeditions(self, count: int):
        if count <= 0:
            print("⏭️ No hay expediciones para enviar.")
            return

        await self.page.goto(self.cfg.MAIN_EXPEDITION_PLANET)
        await page_ready(self.page)
        await self.page.goto(self.cfg.FLEET_DISPATCH)
        await page_ready(self.page)

        for i in range(count):
            print(f"— Enviando expedición {i+1}/{count}")
            await self._load_fleet(self.cfg.EXPEDITION_FLEET)
            await safe_click(self.page, Sel.CONTINUE_TO_FLEET2, delay_ms=100)
            await page_ready(self.page)

            # Sector destino 16
            await safe_fill(self.page, Sel.POSITION_INPUT, "16")
            await human_pause(0.5, 1.2)

            # Botón misión expedición (15)
            await safe_click(self.page, Sel.MISSION_EXPEDITION_BTN, delay_ms=120)
            await human_pause(0.3, 0.8)

            # Enviar
            await safe_click(self.page, Sel.SEND_FLEET_BTN, delay_ms=120)
            print("   ✅ Expedición enviada")

            # Regresar al dispatch para la siguiente
            await asyncio.sleep(random.uniform(1.5, 4.0))
            await self.page.goto(self.cfg.FLEET_DISPATCH)
            await page_ready(self.page)

        print("✨ Todas las expediciones disponibles fueron enviadas.")

    async def _load_fleet(self, comp: Dict[str, int]):
        # Mapeo simple: clave → xpath
        mapping = {
            "cargueras": Sel.SHIP_CARGUERAS,
            "sonda": Sel.SHIP_SONDA,
            "reaper": Sel.SHIP_REAPER,
            "pathfinder": Sel.SHIP_PATHFINDER,
        }
        # Mezclamos el orden de carga para parecer menos robótico
        keys = list(comp.keys())
        random.shuffle(keys)
        for k in keys:
            qty = comp.get(k, 0)
            if qty <= 0:
                continue
            xp = mapping.get(k)
            if not xp:
                continue
            try:
                await safe_fill(self.page, xp, str(qty))
                print(f"   + {qty} {k}")
                await asyncio.sleep(random.uniform(0.10, 0.30))
            except Exception as e:
                print(f"   ❌ Error cargando {k}: {e}")


# ╔════════════════════════════════════════════════════════════════════════╗
# ║ DISCOVERY MANAGER                                                      ║
# ╚════════════════════════════════════════════════════════════════════════╝

class DiscoveryManager:
    def __init__(self, cfg: Config, page: Page):
        self.cfg = cfg
        self.page = page

    async def send_until_full_or_hops(self, fleet_mgr: FleetManager):
        """En galaxia: envía descubrimientos; si quedan slots libres, avanza de sistema."""
        await self.page.goto(self.cfg.GALAXY_VIEW)
        await page_ready(self.page)

        hops = 0
        while hops <= self.cfg.MAX_SYSTEM_HOPS:
            slots = await fleet_mgr.check_slots()
            if slots["free_slots"] <= 0:
                print("🟢 Sin slots de flota libres: no se envían descubrimientos.")
                return

            # Intentamos enviar descubrimientos en este sistema
            try:
                await safe_click(self.page, Sel.DISCOVERIES_BTN, timeout=8000, delay_ms=80)
                print("🛰️  Descubrimientos enviados en el sistema actual.")
                await asyncio.sleep(random.uniform(1.0, 2.0))
            except Exception as e:
                print(f"ℹ️  No se pudo pulsar Descubrimientos aquí (quizás ya enviado o no disponible): {e}")

            # Reevaluar slots
            slots = await fleet_mgr.check_slots()
            if slots["free_slots"] <= 0:
                print("✅ Slots de flota ocupados tras descubrimientos.")
                return

            # Aún sobran slots → avanzar de sistema
            hops += 1
            if hops > self.cfg.MAX_SYSTEM_HOPS:
                print("⛔ Límite de hops alcanzado, deteniendo descubrimientos.")
                return
            try:
                await safe_click(self.page, Sel.NEXT_SYSTEM_BTN, timeout=6000, delay_ms=60)
                print(f"➡️  Avanzando al siguiente sistema (hop {hops}/{self.cfg.MAX_SYSTEM_HOPS}).")
                await asyncio.sleep(random.uniform(0.8, 1.6))
            except Exception as e:
                print(f"❌ No se pudo cambiar de sistema: {e}")
                return


# ╔════════════════════════════════════════════════════════════════════════╗
# ║ ATTACK MONITOR                                                         ║
# ╚════════════════════════════════════════════════════════════════════════╝

class AttackMonitor:
    def __init__(self, page: Page, notifier: Notifier):
        self.page = page
        self.notifier = notifier

    async def check(self) -> bool:
        try:
            el = await self.page.query_selector(Sel.ATTACK_ICON)
            if el:
                print("⚠️ Ataque detectado")
                await self.notifier.send("⚠️ OGame Bot: ¡Ataque detectado!")
                return True
            print("✅ Sin ataques detectados")
            return False
        except Exception as e:
            print(f"❌ Error comprobando ataques: {e}")
            return False


# ╔════════════════════════════════════════════════════════════════════════╗
# ║ GAME MANAGER (ORQUESTADOR)                                             ║
# ╚════════════════════════════════════════════════════════════════════════╝

class GameManager:
    def __init__(self, session: SessionManager):
        self.session = session
        self.page: Optional[Page] = None
        self.notifier = session.notifier

        # Ciclos
        self.short_cycles_left = random.randint(*CFG.SHORT_CYCLES_RANGE)

    async def run(self):
        while True:
            try:
                self.page = await self.session.ensure_logged_in()
                page = self.page
                assert page is not None

                # Tocamos actividad: ir/volver para parecer humano
                await page.goto(CFG.MAIN_EXPEDITION_PLANET)
                await page_ready(page)

                fleet_mgr = FleetManager(CFG, page)
                disc_mgr = DiscoveryManager(CFG, page)
                attack = AttackMonitor(page, self.notifier)

                # Si hay ataque, avisamos y hacemos un pequeño random wait
                if await attack.check():
                    await asyncio.sleep(random.uniform(10, 20))
                else:
                    slots = await fleet_mgr.check_slots()

                    # 1) Llenar expediciones primero
                    if slots["expedition_slots"] > 0:
                        await fleet_mgr.send_expeditions(slots["expedition_slots"])
                        slots = await fleet_mgr.check_slots()

                    # 2) Usar slots de flota sobrantes para Descubrimientos
                    if slots["free_slots"] > 0:
                        await disc_mgr.send_until_full_or_hops(fleet_mgr)

            except Exception as e:
                print(f"💥 Error en ciclo principal: {e}. Reintentando login…")
                # Forzar relogin en el próximo ciclo
                self.session.page = None

            # Timings de ciclo
            self.short_cycles_left -= 1
            if self.short_cycles_left > 0:
                wait_time = pick_delay(*CFG.SHORT_WAIT_RANGE)
                print(f"⏳ Próximo ciclo corto en {wait_time}s")
            else:
                self.short_cycles_left = random.randint(*CFG.SHORT_CYCLES_RANGE)
                wait_time = pick_delay(*CFG.LONG_WAIT_RANGE)
                print(f"😴 Descanso largo de {wait_time//60} min")

            await asyncio.sleep(wait_time)


# ╔════════════════════════════════════════════════════════════════════════╗
# ║ MAIN                                                                    ║
# ╚════════════════════════════════════════════════════════════════════════╝

async def main():
    notifier = Notifier(CFG.TELEGRAM_TOKEN, CFG.TELEGRAM_CHAT_ID)
    async with SessionManager(CFG, notifier) as session:
        manager = GameManager(session)
        await manager.run()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("👋 Salida solicitada por el usuario.")

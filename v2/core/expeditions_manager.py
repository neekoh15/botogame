# core/expeditions_manager.py
import asyncio
import random
import re
import yaml
from playwright.async_api import Page
from core.planet_manager import PlanetManager


class ExpeditionsManager:
    def __init__(
        self,
        planet_manager: PlanetManager,
        ships_config: str = "assets/ships.yml",
        fleet_config: str = "assets/fleet.yml",
        expeditions_config: str = "assets/expeditions.yml",
    ):
        self.pm = planet_manager

        with open(ships_config, "r", encoding="utf-8") as f:
            self.ships = yaml.safe_load(f)

        with open(fleet_config, "r", encoding="utf-8") as f:
            self.fleet_cfg = yaml.safe_load(f)["fleet"]

        with open(expeditions_config, "r", encoding="utf-8") as f:
            self.expeditions_cfg = yaml.safe_load(f)["expeditions"]

        # flota de expedición leída del YAML
        self.expedition_fleet = self.expeditions_cfg["fleet"]

    async def check_expeditions_slots(self, page: Page) -> int:
        """Devuelve slots libres"""
        await page.click(self.fleet_cfg["menu_button"]["selector"])
        await page.wait_for_load_state("domcontentloaded")

        exp_text = await page.text_content(self.fleet_cfg["slots_text"]["selector"])
        print(f"Expediciones detectadas: {exp_text}")

        match = re.search(r"(\d+)/(\d+)", exp_text or "")
        if not match:
            print("❌ No se pudo leer la cantidad de expediciones.")
            return 0

        used, total = map(int, match.groups())
        available = total - used
        print(f"Usadas: {used}, Totales: {total}, Disponibles: {available}")
        return available

    async def send_expeditions(self, page: Page, available: int):
        planet = self.pm.get_expeditions()
        if not planet:
            raise ValueError("No se encontró el planeta de expediciones configurado")

        # Ir al planeta de expediciones
        await page.goto(planet["url"])
        await page.click(self.fleet_cfg["menu_button"]["selector"])
        await page.wait_for_load_state("domcontentloaded")

        for i in range(available):
            print(f"--- Expedición {i+1} de {available} ---")

            # cargar naves desde ships.yml + expeditions.yml
            for ship_key, qty in self.expedition_fleet.items():
                ship = self.ships.get(ship_key)
                if not ship:
                    print(f"⚠️ Nave {ship_key} no definida en ships.yml")
                    continue

                try:
                    input_el = await page.query_selector(ship["selector"])
                    if input_el:
                        await input_el.fill(str(qty))
                        print(f"   + {qty} {ship['name']} cargadas")
                except Exception as e:
                    print(f"   ❌ Error cargando {ship_key}: {e}")
                await asyncio.sleep(0.150)

            # paso 2
            await page.click(self.fleet_cfg["continue_step2"]["selector"], delay=120)
            await page.wait_for_load_state("domcontentloaded")
            await asyncio.sleep(1)

            # posición 16 (expediciones)
            await page.fill(self.fleet_cfg["position_input"]["selector"], "")
            await page.type(self.fleet_cfg["position_input"]["selector"], "16")
            await asyncio.sleep(1)

            # misión expedición
            expedition_btn = await page.wait_for_selector(
                self.fleet_cfg["mission_expedition"]["selector"], state="visible"
            )
            await expedition_btn.wait_for_element_state("enabled")
            await expedition_btn.click(delay=120)
            await asyncio.sleep(1)

            # enviar
            await page.click(self.fleet_cfg["send_fleet"]["selector"], delay=120)
            print(f"✅ Expedición {i+1} enviada")

            await asyncio.sleep(random.randint(5, 20))

            # volver al menú flota
            await page.click(self.fleet_cfg["menu_button"]["selector"])
            await page.wait_for_load_state("domcontentloaded")

        print("✨ Todas las expediciones fueron enviadas")

    async def run(self, page: Page):
        available = await self.check_expeditions_slots(page)
        if available > 0:
            print(f"🚀 Enviando {available} expediciones")
            await self.send_expeditions(page, available)
        else:
            print("⚠️ No hay espacios de expedición disponibles.")

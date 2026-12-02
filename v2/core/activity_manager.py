# core/activity_manager.py
import asyncio
import random
import time
from typing import List
from core.planet_manager import PlanetManager


class ActivityManager:
    def __init__(self, planet_manager: PlanetManager):
        self.pm = planet_manager
        self.selected_planets: List[str] = []
        self.last_refresh = 0
        self.refresh_interval = 3600

    def refresh_selection(self):
        main = self.pm.get_main()
        exped = self.pm.get_expeditions()

        if not main or not exped:
            raise ValueError("No se encontró el planeta principal o de expediciones")

        fixed = [main["url"], exped["url"]]

        # resto
        others = [p["url"] for p in self.pm.get_all() if p["url"] not in fixed]
        random_sample = random.sample(others, k=min(3, len(others)))

        self.selected_planets = fixed + random_sample
        self.last_refresh = time.time()

    async def simulate_presence(self):
        if (time.time() - self.last_refresh) > self.refresh_interval or not self.selected_planets:
            await self.pm.refresh_planets()
            self.refresh_selection()

        for url in self.selected_planets:
            print(f"🖱️ Visitando planeta {url}")
            await self.pm.page.goto(url)
            await self.pm.page.wait_for_load_state("domcontentloaded")
            await asyncio.sleep(random.randint(2, 5))

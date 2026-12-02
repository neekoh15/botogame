# core/game_manager.py
import asyncio
from core.planet_manager import PlanetManager
from core.activity_manager import ActivityManager
from core.expeditions_manager import ExpeditionsManager


class GameManager:
    def __init__(self, page):
        """
        Recibe la página ya autenticada desde SessionManager
        """
        self.page = page
        self.planet_manager: PlanetManager | None = None
        self.activity_manager: ActivityManager | None = None
        self.expeditions_manager: ExpeditionsManager | None = None

    async def init(self):
        """Inicializa managers de planetas, actividad y expediciones"""
        self.planet_manager = PlanetManager(self.page)
        await self.planet_manager.refresh_planets()

        self.activity_manager = ActivityManager(self.planet_manager)
        self.expeditions_manager = ExpeditionsManager(self.planet_manager)

    async def run_cycle(self):
        """Ejecuta un ciclo de automatización"""
        # 1. marcar presencia
        await self.activity_manager.simulate_presence()

        # 2. mandar expediciones
        await self.expeditions_manager.run(self.page)

    async def run(self):
        """Loop principal de automatización"""
        while True:
            try:
                await self.run_cycle()
                # descansar entre ciclos (ej. 15 minutos)
                await asyncio.sleep(900)
            except Exception as e:
                print(f"❌ Error en GameManager: {e}")
                await asyncio.sleep(30)

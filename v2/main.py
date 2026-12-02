import asyncio
from core.session_manager import SessionManager
from core.game_manager import GameManager


class BotCoordinator:
    def __init__(self, sm: SessionManager, gm: GameManager):
        self.sm = sm
        self.gm = gm
        self.lock = asyncio.Lock()  # 🔒 asegura exclusión mutua

    async def session_supervisor(self, interval: int = 300):
        """Verifica periódicamente la sesión y reloguea si hace falta"""
        while True:
            async with self.lock:
                await self.sm.ensure_session()
                print("🔄 Sesión verificada/relogueada")
            await asyncio.sleep(interval)

    async def game_automation(self):
        """Ejecuta la lógica de automatización global (GameManager)"""
        while True:
            async with self.lock:
                page = await self.sm.ensure_session()
                self.gm.page = page  # aseguramos que GameManager use la última página válida
                print("⚙️ Ejecutando GameManager...")
                await self.gm.run_cycle()
            await asyncio.sleep(60)  # se ajusta según el ritmo que quieras


async def main():
    sm = SessionManager(max_retries=3)
    await sm.start_browser(headless=True)
    page = await sm.login()

    gm = GameManager(page)
    await gm.init()  # inicializamos planet_manager, activity_manager, expeditions_manager

    bot = BotCoordinator(sm, gm)

    # Ambos corren en paralelo pero sincronizados por lock
    await asyncio.gather(
        bot.session_supervisor(interval=300),
        bot.game_automation(),
    )


if __name__ == "__main__":
    asyncio.run(main())

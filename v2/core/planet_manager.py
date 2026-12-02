# core/planet_manager.py
from typing import List, Optional, Dict
from playwright.async_api import Page


class PlanetManager:
    def __init__(
        self,
        page: Page,
        main_planet_name: Optional[str] = "Helium",
        main_planet_coords: Optional[str] = "[2:191:12]",
        expeditions_planet_name: Optional[str] = "Carbon",
        expeditions_planet_coords: Optional[str] = "[6:191:8]",
    ):
        self.page = page
        self._planets: List[Dict[str, str]] = []

        # configuración de planetas clave
        self.main_planet_name = main_planet_name
        self.main_planet_coords = main_planet_coords
        self.expeditions_planet_name = expeditions_planet_name
        self.expeditions_planet_coords = expeditions_planet_coords

    async def refresh_planets(self):
        """Carga/actualiza la lista de planetas desde el DOM"""
        nodes = await self.page.query_selector_all("#planetList .smallplanet a.planetlink")
        planets = []

        for node in nodes:
            url = await node.get_attribute("href")
            name_el = await node.query_selector(".planet-name")
            coords_el = await node.query_selector(".planet-koords")

            name = await name_el.inner_text() if name_el else None
            coords = await coords_el.inner_text() if coords_el else None

            if url and name and coords:
                planets.append({"name": name.strip(), "coords": coords.strip(), "url": url})

        self._planets = planets
        return planets

    def get_all(self) -> List[Dict[str, str]]:
        return self._planets

    def _find_planet(self, name: Optional[str], coords: Optional[str]) -> Optional[Dict[str, str]]:
        if name:
            for p in self._planets:
                if p["name"].lower() == name.lower():
                    return p
        if coords:
            for p in self._planets:
                if p["coords"] == coords:
                    return p
        return None

    def get_main(self) -> Optional[Dict[str, str]]:
        return self._find_planet(self.main_planet_name, self.main_planet_coords)

    def get_expeditions(self) -> Optional[Dict[str, str]]:
        return self._find_planet(self.expeditions_planet_name, self.expeditions_planet_coords)

# core/event_manager.py
import datetime
from typing import List, Dict

class Event:
    def __init__(self, event_id: str, mission_type: int, return_flight: bool, arrival_time: int,
                 origin: str, destination: str, countdown: str, ships: Dict[str, int] | None = None):
        self.event_id = event_id
        self.mission_type = mission_type
        self.return_flight = return_flight
        self.arrival_time = arrival_time
        self.origin = origin
        self.destination = destination
        self.countdown = countdown
        self.ships = ships or {}

    @property
    def eta(self) -> datetime.timedelta:
        """Tiempo restante hasta llegada"""
        return datetime.timedelta(seconds=self.arrival_time - int(datetime.datetime.now().timestamp()))

    def __repr__(self):
        return (f"<Event id={self.event_id} type={self.mission_type} "
                f"return={self.return_flight} origin={self.origin} "
                f"dest={self.destination} eta={self.eta}>")

class EventManager:
    def __init__(self, page):
        self.page = page
        self.events: List[Event] = []

    async def refresh(self):
        """Refresca los eventos de la tabla 'eventContent'"""
        rows = await self.page.query_selector_all("//table[@id='eventContent']//tr[@class='eventFleet']")
        self.events = []

        for row in rows:
            event_id = await row.get_attribute("id")
            mission_type = int(await row.get_attribute("data-mission-type"))
            return_flight = (await row.get_attribute("data-return-flight")) == "true"
            arrival_time = int(await row.get_attribute("data-arrival-time"))

            countdown = await row.query_selector_eval(".countDown span", "el => el.textContent.trim()")
            origin = await row.query_selector_eval(".originFleet", "el => el.textContent.trim()")
            destination = await row.query_selector_eval(".destCoords a", "el => el.textContent.trim()")

            # TODO: parsear tooltip de detallesFleet para obtener cantidad de naves
            ships = {}

            self.events.append(Event(event_id, mission_type, return_flight,
                                     arrival_time, origin, destination, countdown, ships))

    def get_expeditions(self) -> List[Event]:
        """Devuelve solo expediciones activas"""
        return [e for e in self.events if e.mission_type == 15]

    def available_expedition_slots(self, total_slots: int) -> int:
        """Calcula cuántos slots de expedición están libres"""
        used = len(self.get_expeditions())
        return max(0, total_slots - used)

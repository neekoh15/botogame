"""ExpeditionDispatcher: sends the plans in order and stops on the first refusal."""

import asyncio
from collections.abc import Mapping

from ogame_bot.domain.expeditions import ExpeditionDispatcher, ExpeditionPolicy
from ogame_bot.game.catalog import load_catalog
from ogame_bot.game.contracts import ActionResult, Coords, FleetStatus, GameActionError, TechId

CATALOG = load_catalog()
HOME = Coords(2, 77, 8)
LARGE = CATALOG.resolve("transporterLarge").id


class FakePort:
    """Serves one status and records sends; `results` is consumed in order."""

    def __init__(self, status: FleetStatus, results: list[ActionResult | Exception]) -> None:
        self._status = status
        self._results = results
        self.sent: list[tuple[Mapping[TechId, int], Coords]] = []

    async def fleet_status(self) -> FleetStatus:
        return self._status

    async def send_expedition(
        self, ships: Mapping[TechId, int], target_coords: Coords, policy: ExpeditionPolicy
    ) -> ActionResult:
        self.sent.append((ships, target_coords))
        outcome = self._results[len(self.sent) - 1]
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def _dispatch(results: list[ActionResult | Exception]) -> tuple[FakePort, tuple]:
    status = FleetStatus(0, 10, 0, 3, {LARGE: 9})
    port = FakePort(status, results)
    dispatcher = ExpeditionDispatcher(port, ExpeditionPolicy(), HOME, CATALOG)
    return port, asyncio.run(dispatcher.advance())


def test_sends_every_plan_to_position_16_of_the_home_system() -> None:
    ok = ActionResult(ok=True)
    port, sent = _dispatch([ok, ok, ok])
    assert [ships[LARGE] for ships, _ in port.sent] == [3, 3, 3]
    assert {target for _, target in port.sent} == {Coords(2, 77, 16)}
    assert len(sent) == 3


def test_stops_this_tick_on_the_first_refused_send() -> None:
    port, sent = _dispatch([ActionResult(ok=True), ActionResult(ok=False, message="slots full")])
    assert len(port.sent) == 2
    assert len(sent) == 1


def test_a_game_error_stops_the_tick_and_keeps_what_was_sent() -> None:
    port, sent = _dispatch([ActionResult(ok=True), GameActionError("bash limit")])
    assert len(port.sent) == 2
    assert len(sent) == 1

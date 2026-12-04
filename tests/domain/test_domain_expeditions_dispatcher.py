"""ExpeditionDispatcher: sends the plans in order and stops on the first refusal."""

import asyncio
from collections.abc import Mapping

from ogame_bot.domain.expeditions import ExpeditionDispatcher, ExpeditionPolicy
from ogame_bot.game.catalog import load_catalog
from ogame_bot.game.contracts import ActionResult, Coords, FleetStatus, GameActionError, TechId
from ogame_bot.game.fuel import INSUFFICIENT_FUEL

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


def _dispatcher(status: FleetStatus, results: list[ActionResult | Exception], now: list[float]):
    port = FakePort(status, results)
    return port, ExpeditionDispatcher(port, ExpeditionPolicy(), HOME, CATALOG, lambda: now[0])


def test_no_expedition_slots_means_no_send() -> None:
    port, dispatcher = _dispatcher(FleetStatus(0, 10, 0, 0, {LARGE: 2}), [], [0.0])
    assert asyncio.run(dispatcher.advance()) == ()
    assert port.sent == []


def test_a_refusal_is_not_retried_until_the_backoff_passes() -> None:
    now = [0.0]
    refused = ActionResult(ok=False, message="research Astrophysics")
    port, dispatcher = _dispatcher(
        FleetStatus(0, 10, 0, 1, {LARGE: 2}), [refused, ActionResult(ok=True)], now
    )
    asyncio.run(dispatcher.advance())
    now[0] = 599.0
    asyncio.run(dispatcher.advance())
    assert len(port.sent) == 1
    now[0] = 601.0
    assert len(asyncio.run(dispatcher.advance())) == 1
    assert len(port.sent) == 2


def test_a_status_change_ends_the_backoff() -> None:
    port, dispatcher = _dispatcher(
        FleetStatus(0, 10, 0, 1, {LARGE: 2}), [ActionResult(ok=False), ActionResult(ok=True)], [0.0]
    )
    asyncio.run(dispatcher.advance())
    port._status = FleetStatus(0, 10, 0, 1, {LARGE: 5})
    asyncio.run(dispatcher.advance())
    assert len(port.sent) == 2


def test_no_astrophysics_means_no_send_even_with_slots() -> None:
    port = FakePort(FleetStatus(0, 10, 0, 2, {LARGE: 4}), [ActionResult(ok=True)] * 2)
    dispatcher = ExpeditionDispatcher(
        port, ExpeditionPolicy(), HOME, CATALOG, astrophysics_level=lambda: 0
    )
    assert asyncio.run(dispatcher.advance()) == ()
    assert port.sent == []
    dispatcher = ExpeditionDispatcher(
        port, ExpeditionPolicy(), HOME, CATALOG, astrophysics_level=lambda: 1
    )
    assert asyncio.run(dispatcher.advance())


def test_a_try_again_refusal_is_retried_next_tick() -> None:
    try_again = ActionResult(ok=False, message="LOCA_ERROR_INQUIRY_NOT_WORKED_TRYAGAIN")
    port, dispatcher = _dispatcher(
        FleetStatus(0, 10, 0, 1, {LARGE: 2}), [try_again, ActionResult(ok=True)], [0.0]
    )
    asyncio.run(dispatcher.advance())
    assert len(asyncio.run(dispatcher.advance())) == 1
    assert len(port.sent) == 2


def test_a_fuel_shortage_is_retried_next_tick_without_backoff() -> None:
    short = ActionResult(
        ok=False, message="falta deuterio", raw={"error": INSUFFICIENT_FUEL, "needed": 259}
    )
    port, dispatcher = _dispatcher(
        FleetStatus(0, 10, 0, 1, {LARGE: 2}), [short, short, ActionResult(ok=True)], [0.0]
    )
    assert asyncio.run(dispatcher.advance()) == ()
    assert asyncio.run(dispatcher.advance()) == ()
    assert len(asyncio.run(dispatcher.advance())) == 1
    assert len(port.sent) == 3


def test_a_fuel_shortage_is_logged_once_until_the_amount_changes(caplog) -> None:
    def short(needed: int) -> ActionResult:
        return ActionResult(
            ok=False, message="falta", raw={"error": INSUFFICIENT_FUEL, "needed": needed}
        )

    results = [short(259), short(259), short(300)]
    _, dispatcher = _dispatcher(FleetStatus(0, 10, 0, 1, {LARGE: 2}), results, [0.0])
    with caplog.at_level("WARNING"):
        for _ in results:
            asyncio.run(dispatcher.advance())
    assert len(caplog.records) == 2

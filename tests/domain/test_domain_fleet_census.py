"""FleetCensus: docked + in flight per type, where it feeds the cargo cap and the pathfinders."""

import asyncio
import logging
from dataclasses import dataclass

from ogame_bot.domain.allocation import AllocationConfig
from ogame_bot.domain.cargo_cap import CargoCap
from ogame_bot.domain.fleet_census import CensusReader, FleetCensus, census_of
from ogame_bot.domain.standing import CargoStandingOrder
from ogame_bot.game.contracts import FleetStatus, GameError, Resources
from ogame_bot.game.fleet_movements import FleetMovement

ASTRO = {"astrophysicsTechnology": 1}
PATHFINDER_READY = {"shipyard": 5, "hyperspaceDriveTechnology": 2, "shieldingTechnology": 4}
RICH = Resources(metal=1_000_000, crystal=1_000_000, deuterium=1_000_000)


def _fleet(ships: dict[str, int], fleet_id: int = 1) -> FleetMovement:
    return FleetMovement(fleet_id, None, None, None, False, ships)


@dataclass
class _Movements:
    fleets: tuple[FleetMovement, ...] = ()
    error: GameError | None = None
    reads: int = 0

    async def fleet_movements(self) -> tuple[FleetMovement, ...]:
        self.reads += 1
        if self.error is not None:
            raise self.error
        return self.fleets


@dataclass
class _Status:
    status: FleetStatus

    async def fleet_status(self) -> FleetStatus:
        return self.status


def _status(used: int = 1, expeditions: int = 5) -> FleetStatus:
    return FleetStatus(used, 5, used, expeditions, {})


def test_census_sums_planets_and_in_flight_into_the_total(make_real_account):
    account, _ = make_real_account({"transporterSmall": 4, "explorer": 2}, RICH)
    census = census_of(account, [_fleet({"transporterSmall": 6}), _fleet({"explorer": 1}, 2)])
    assert census.planet == {"transporterSmall": 4, "explorer": 2}
    assert census.in_flight == {"transporterSmall": 6, "explorer": 1}
    assert (census.total("transporterSmall"), census.total("explorer")) == (10, 3)
    assert census.docked[1] == {"transporterSmall": 4, "explorer": 2}


def test_unknown_in_flight_leaves_the_total_as_docked_only(make_real_account):
    account, _ = make_real_account({"transporterSmall": 4}, RICH)
    census = census_of(account, None)
    assert not census.in_flight_known and census.total("transporterSmall") == 4


def test_cargo_cap_owned_counts_ships_in_flight(make_real_account):
    account, _ = make_real_account({**ASTRO, "transporterSmall": 4}, RICH)
    config, status = AllocationConfig(), _status()
    docked = CargoCap.of(account, config, status).owned
    census = census_of(account, [_fleet({"transporterSmall": 6})])
    assert CargoCap.of(account, config, status, census).owned == docked * 10 / 4


def _explorer_orders(account, status, movements):
    order = CargoStandingOrder(_Status(status), AllocationConfig(), CensusReader(movements))
    orders = asyncio.run(order.run(account, 0.0))
    return [(o.item, o.amount) for o in orders if o.item == "explorer"]


def test_pathfinder_top_up_counts_every_pathfinder_in_flight(make_real_account):
    account, _ = make_real_account({**PATHFINDER_READY, **ASTRO, "explorer": 1}, RICH)
    # slots 4; 1 docked + 2 in flight in the census -> 1 wanted
    movements = _Movements((_fleet({"explorer": 2}),))
    assert _explorer_orders(account, _status(2, 4), movements) == [("explorer", 1)]
    # one expedition out with no pathfinder: the fallback guess (one per expedition) says 2
    movements = _Movements((_fleet({"transporterSmall": 9}),))
    assert _explorer_orders(account, _status(1, 4), movements) == [("explorer", 3)]


def test_pathfinder_top_up_falls_back_when_movements_are_unreadable(make_real_account, caplog):
    account, _ = make_real_account({**PATHFINDER_READY, **ASTRO, "explorer": 1}, RICH)
    movements = _Movements(error=GameError("boom"))
    with caplog.at_level(logging.WARNING):
        # fallback formula: slots 4 - (1 docked + 2 expeditions out) = 1
        assert _explorer_orders(account, _status(2, 4), movements) == [("explorer", 1)]
    assert "unreadable" in caplog.text


def test_no_movement_request_when_no_fleet_is_out(make_real_account):
    account, _ = make_real_account({**ASTRO, "transporterSmall": 4}, RICH)
    movements = _Movements((_fleet({"transporterSmall": 6}),))
    census = asyncio.run(CensusReader(movements).read(account, _status(0, 3)))
    assert movements.reads == 0 and census.in_flight == {}


def test_fleet_line_is_logged_only_when_the_census_changes(make_real_account, caplog):
    account, _ = make_real_account({"transporterSmall": 4}, RICH)
    movements = _Movements((_fleet({"transporterSmall": 6}),))
    reader = CensusReader(movements, lambda key: "Carguero chico")
    with caplog.at_level(logging.INFO):
        for _ in range(2):
            asyncio.run(reader.read(account, _status()))
        movements.fleets = (_fleet({"transporterSmall": 7}),)
        asyncio.run(reader.read(account, _status()))
    lines = [r.message for r in caplog.records if r.message.startswith("Flota")]
    assert lines == [
        "Flota (total/planeta/vuelo): Carguero chico 10/4/6",
        "Flota (total/planeta/vuelo): Carguero chico 11/4/7",
    ]


def test_types_are_ordered_largest_total_first():
    census = FleetCensus({1: {"a": 1, "b": 5}}, {"a": 1, "c": 9})
    assert census.keys() == ["c", "b", "a"]

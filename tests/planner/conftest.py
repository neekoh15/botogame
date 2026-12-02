"""Shared builders for planner tests."""

import pytest

from ogame_bot.planner.contracts import (
    AccountState,
    Amounts,
    PlanetParams,
    PlanetState,
    PlayerClass,
    Snapshot,
)


@pytest.fixture
def make_planet():
    """Build a PlanetState with sensible defaults; override what the test cares about."""

    def build(planet_id: int = 1, **overrides) -> PlanetState:
        fields = {
            "planet_id": planet_id,
            "params": PlanetParams(position=8, max_temperature=40),
            "buildings": {},
            "units": {},
            "stock": Amounts(),
        }
        return PlanetState(**{**fields, **overrides})

    return build


@pytest.fixture
def make_snapshot(make_planet):
    """Build a Snapshot over the given planets (default: one planet, id 1, the lab planet)."""

    def build(planets=None, research=None, research_planet_id: int = 1) -> Snapshot:
        return Snapshot(
            taken_at=0.0,
            account=AccountState(PlayerClass.DISCOVERER, research or {}),
            planets=tuple(planets if planets is not None else [make_planet(1)]),
            research_planet_id=research_planet_id,
        )

    return build

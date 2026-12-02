"""Tests of the build/research/demolish/cancel actions against fake collaborators."""

import asyncio
import functools

import pytest

from ogame_bot.game import actions, endpoints
from ogame_bot.game.contracts import (
    Cost,
    GameActionError,
    Tech,
    TechCategory,
    TechDetails,
    UnknownTechError,
)
from tests.fakes import POST_ACTION, FakeGameClient

MINE = Tech(1, "metalMine", "Metal Mine", TechCategory.BUILDING, "supplies")
ESPIONAGE = Tech(106, "espionageTechnology", "Espionage", TechCategory.RESEARCH, "research")
CRUISER = Tech(206, "cruiser", "Cruiser", TechCategory.SHIP, "shipyard")
LASER = Tech(402, "laser", "Light Laser", TechCategory.DEFENSE, "defenses")
LF_HOUSING = Tech(11101, "housing", "Residential", TechCategory.LF_BUILDING, "lfbuildings")
TECHS = {t.id: t for t in (MINE, ESPIONAGE, CRUISER, LASER, LF_HOUSING)}

OK = {"status": "success", "message": "queued"}


def run_sync(test):
    """Run an async test body to completion (the project has no async pytest plugin)."""

    @functools.wraps(test)
    def wrapper(*args, **kwargs):
        return asyncio.run(test(*args, **kwargs))

    return wrapper


class FakeCatalog:
    def resolve(self, ref: str | int) -> Tech:
        try:
            return TECHS[int(ref)]
        except (KeyError, ValueError):
            raise UnknownTechError(f"unknown {ref}") from None

    def by_category(self, category: TechCategory) -> list[Tech]:
        return [t for t in TECHS.values() if t.category == category]

    def all(self) -> list[Tech]:
        return list(TECHS.values())


def reader(max_buildable: int):
    async def read(tech: Tech, *, planet_id: int | None = None) -> TechDetails:
        return TechDetails(tech, Cost(), max_buildable)

    return read


def client() -> FakeGameClient:
    fake = FakeGameClient()
    fake.script(POST_ACTION, "buildlistactions", "scheduleEntry", OK)
    fake.script(POST_ACTION, "buildlistactions", "cancelEntry", OK)
    return fake


def posts(fake: FakeGameClient, action: str):
    return fake.calls_to(POST_ACTION, "buildlistactions", action)


@pytest.mark.parametrize(
    ("action", "tech", "mode"),
    [
        (actions.build_building, MINE, endpoints.MODE_BUILD),
        (actions.research, ESPIONAGE, endpoints.MODE_BUILD),
        (actions.build_lf_building, LF_HOUSING, endpoints.MODE_BUILD),
        (actions.demolish, MINE, endpoints.MODE_DEMOLISH),
        (actions.demolish, LF_HOUSING, endpoints.MODE_DEMOLISH),
    ],
)
@run_sync
async def test_single_level_actions_post_one_level(action, tech, mode) -> None:
    fake = client()
    result = await action(fake, FakeCatalog(), tech.id, planet_id=7)
    (call,) = posts(fake, "scheduleEntry")
    assert call.data == {"technologyId": tech.id, "amount": 1, "mode": mode}
    assert call.planet_id == 7
    assert result.ok
    assert result.raw == OK


@pytest.mark.parametrize(
    ("action", "ref"),
    [
        (actions.build_building, ESPIONAGE.id),
        (actions.research, MINE.id),
        (actions.build_lf_building, MINE.id),
        (actions.demolish, ESPIONAGE.id),
    ],
)
@run_sync
async def test_wrong_category_is_rejected_before_any_request(action, ref) -> None:
    fake = client()
    with pytest.raises(ValueError, match="expected"):
        await action(fake, FakeCatalog(), ref)
    assert fake.calls == []


@pytest.mark.parametrize(
    ("action", "wrong", "right"),
    [(actions.build_ship, MINE, CRUISER), (actions.build_defense, CRUISER, LASER)],
)
@run_sync
async def test_unit_actions_check_category_and_clamp(action, wrong, right) -> None:
    fake = client()
    with pytest.raises(ValueError):
        await action(fake, FakeCatalog(), reader(5), wrong.id, 1)
    assert fake.calls == []

    result = await action(fake, FakeCatalog(), reader(5), right.id, 50, planet_id=3)
    (call,) = posts(fake, "scheduleEntry")
    assert call.data["amount"] == 5
    assert call.data["technologyId"] == right.id
    assert call.planet_id == 3
    assert result.ok


@run_sync
async def test_unit_amount_below_max_is_kept() -> None:
    fake = client()
    await actions.build_ship(fake, FakeCatalog(), reader(10), CRUISER.id, 4)
    assert posts(fake, "scheduleEntry")[0].data["amount"] == 4


@run_sync
async def test_unit_max_zero_sends_nothing_and_is_not_ok() -> None:
    fake = client()
    result = await actions.build_ship(fake, FakeCatalog(), reader(0), CRUISER.id, 3)
    assert not result.ok
    assert result.message
    assert fake.calls == []


@pytest.mark.parametrize("amount", [0, -2])
@run_sync
async def test_unit_amount_must_be_positive(amount) -> None:
    fake = client()
    with pytest.raises(ValueError):
        await actions.build_defense(fake, FakeCatalog(), reader(5), LASER.id, amount)
    assert fake.calls == []


@run_sync
async def test_cancel_posts_tech_and_list_id() -> None:
    fake = client()
    result = await actions.cancel(fake, FakeCatalog(), CRUISER.id, 42, planet_id=9)
    (call,) = posts(fake, "cancelEntry")
    assert call.data == {"technologyId": CRUISER.id, "listId": 42}
    assert call.planet_id == 9
    assert result.ok


@run_sync
async def test_game_refusal_propagates() -> None:
    fake = FakeGameClient().script(
        POST_ACTION, "buildlistactions", "scheduleEntry", GameActionError("not enough resources")
    )
    with pytest.raises(GameActionError, match="not enough"):
        await actions.build_building(fake, FakeCatalog(), MINE.id)


@run_sync
async def test_unknown_ref_propagates() -> None:
    fake = client()
    with pytest.raises(UnknownTechError):
        await actions.research(fake, FakeCatalog(), 999999)
    assert fake.calls == []

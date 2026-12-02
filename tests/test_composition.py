"""State readers and actions working together, with the real catalog and a real capture."""

import asyncio
import functools
from pathlib import Path

from ogame_bot.game import actions, endpoints, state
from ogame_bot.game.catalog import load_catalog
from tests.fakes import GET_JSON, POST_ACTION, FakeGameClient

DETAILS_204 = Path(__file__).parent / "fixtures" / "state" / "details_204.html"
LIGHT_FIGHTER_ID = 204


def test_build_ship_clamps_the_amount_to_the_max_read_from_real_details():
    html = DETAILS_204.read_text(encoding="utf-8")
    _, max_buildable = state.parse_tech_details(html)
    fake = FakeGameClient()
    payload = {"content": {"technologydetails": html}}
    fake.script(GET_JSON, "technologydetails", "getDetails", payload)
    fake.script(POST_ACTION, "buildlistactions", "scheduleEntry", {"status": "success"})
    details = functools.partial(state.get_tech_details, fake)

    asyncio.run(
        actions.build_ship(fake, load_catalog(), details, "Light Fighter", max_buildable + 50)
    )

    (post,) = fake.calls_to(POST_ACTION, "buildlistactions", "scheduleEntry")
    assert post.data[endpoints.FIELD_AMOUNT] == max_buildable
    assert post.data[endpoints.FIELD_TECHNOLOGY_ID] == LIGHT_FIGHTER_ID

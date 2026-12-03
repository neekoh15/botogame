"""Test doubles shared by the game-layer tests."""

from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ogame_bot.game.contracts import QueryParams

GET_JSON = "get_json"
GET_HTML = "get_html"
POST_ACTION = "post_action"

Scripted = dict[str, Any] | str | Exception


@dataclass(frozen=True)
class Call:
    """One recorded call. `data` is `params` for GETs and `form` for POSTs; `query` is the
    fixed URL flags of a POST. `action` is None for `get_html`; `page_name` is None too."""

    method: str
    page_name: str | None
    component: str
    action: str | None
    data: Mapping[str, str | int]
    query: Mapping[str, str | int]
    planet_id: int | None


class FakeGameClient:
    """In-memory `GameClient`: records calls, replays scripted responses or errors.

    Script a response for a (method, component, action) with `script`; an `Exception` instance
    is raised instead of returned (e.g. `GameActionError("not enough resources")`). Several
    scripted items for one key are consumed in order and the last one repeats. A call with
    nothing scripted raises `AssertionError`, so a test never silently gets an empty answer.
    `get_html` is keyed with `action=None`.
    """

    def __init__(self) -> None:
        self.calls: list[Call] = []
        self._scripts: dict[tuple[str, str, str | None], list[Scripted]] = defaultdict(list)

    def script(
        self, method: str, component: str, action: str | None, *responses: Scripted
    ) -> "FakeGameClient":
        """Queue responses for calls to `method` on `component`/`action`; returns self."""
        self._scripts[(method, component, action)].extend(responses)
        return self

    def calls_to(self, method: str, component: str, action: str | None = None) -> list[Call]:
        """Recorded calls matching method and component (and action when given)."""
        return [
            c
            for c in self.calls
            if c.method == method
            and c.component == component
            and (action is None or c.action == action)
        ]

    def _reply(self, key: tuple[str, str, str | None]) -> Any:
        queue = self._scripts.get(key)
        if not queue:
            raise AssertionError(f"unscripted call to FakeGameClient: {key}")
        item = queue.pop(0) if len(queue) > 1 else queue[0]
        if isinstance(item, Exception):
            raise item
        return item

    async def get_json(
        self,
        page_name: str,
        component: str,
        action: str,
        params: QueryParams | None = None,
        *,
        planet_id: int | None = None,
    ) -> dict[str, Any]:
        self.calls.append(
            Call(GET_JSON, page_name, component, action, dict(params or {}), {}, planet_id)
        )
        return self._reply((GET_JSON, component, action))

    async def get_html(
        self,
        component: str,
        params: QueryParams | None = None,
        *,
        planet_id: int | None = None,
    ) -> str:
        self.calls.append(Call(GET_HTML, None, component, None, dict(params or {}), {}, planet_id))
        return self._reply((GET_HTML, component, None))

    async def post_action(
        self,
        page_name: str,
        component: str,
        action: str,
        form: QueryParams,
        *,
        query: QueryParams | None = None,
        planet_id: int | None = None,
    ) -> dict[str, Any]:
        self.calls.append(
            Call(
                POST_ACTION, page_name, component, action, dict(form), dict(query or {}), planet_id
            )
        )
        return self._reply((POST_ACTION, component, action))


# Path files and levels shared by the domain tests.
RESEARCH = """
[path]
scope = "research"
version = 1

[[step]]
id = "r1"
item = "energyTechnology"
queue = "research"
target = 1
"""

PLANET = """
[path]
scope = "planet-1"
version = 1

[[step]]
id = "b1"
item = "metalMine"
queue = "building"
target = 3
"""

LAB = {"researchLaboratory": 1}

"""Shared plumbing between `actions` and `fleet`: POST an `Endpoint`, turn the reply into a result.

Error policy shared by both modules: a `GameActionError` raised by the action POST itself
propagates to the caller; only a *pre-check* (`fleet.send_fleet`'s target check) turns a refusal
into a not-ok `ActionResult`.
"""

from collections.abc import Mapping
from typing import Any

from ogame_bot.game.contracts import ActionResult, GameClient
from ogame_bot.game.endpoints import Endpoint


async def post_endpoint(
    client: GameClient, endpoint: Endpoint, form: Mapping[str, int], *, planet_id: int | None
) -> dict[str, Any]:
    """POST `form` to `endpoint` (page, component, action and fixed flags) and return the JSON."""
    return await client.post_action(
        endpoint.page,
        endpoint.component,
        endpoint.action or "",
        form,
        query=endpoint.query(),
        planet_id=planet_id,
    )


def to_result(response: Mapping[str, Any]) -> ActionResult:
    """An ok `ActionResult` carrying the game's `message` (if any) and the raw response."""
    return ActionResult(ok=True, message=str(response.get("message") or ""), raw=dict(response))

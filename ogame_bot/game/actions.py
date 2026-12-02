"""State-changing build, research, demolish and cancel actions.

Every action resolves its tech through the injected `Catalog`, checks the category, POSTs
`endpoints.SCHEDULE_ENTRY` (or `CANCEL_ENTRY`) through the injected `GameClient`, and returns an
`ActionResult` built from the response. A game refusal surfaces as `GameActionError`
(carrying the game's message); a wrong category raises `ValueError`; an unknown reference raises
`UnknownTechError`.

Amount semantics for ships and defense: the order's `amount` is clamped to the game's current
`max_buildable` read through the injected `details: TechDetailsReader`
(`functools.partial(state.get_tech_details, client)` satisfies it; tests pass a fake reader), so
a request above what the planet can afford queues the maximum instead of failing; if the
clamped amount is 0 nothing is POSTed and a not-ok `ActionResult` is returned.
Buildings, research and lifeform buildings are always queued one level at a time
(amount 1). `planet_id` None = the selected planet.
"""

from collections.abc import Mapping
from typing import Any

from ogame_bot.game import endpoints
from ogame_bot.game.contracts import (
    ActionResult,
    Catalog,
    GameClient,
    Tech,
    TechCategory,
    TechDetailsReader,
    TechId,
)


def _resolve(catalog: Catalog, ref: str | TechId, *categories: TechCategory) -> Tech:
    """Resolve `ref` and refuse it when its category is not one of `categories`."""
    tech = catalog.resolve(ref)
    if tech.category not in categories:
        wanted = " or ".join(c.value for c in categories)
        raise ValueError(f"{tech.name} is a {tech.category.value}, expected {wanted}")
    return tech


def _to_result(response: Mapping[str, Any]) -> ActionResult:
    return ActionResult(ok=True, message=str(response.get("message") or ""), raw=dict(response))


async def _schedule(
    client: GameClient, tech: Tech, amount: int, mode: int, planet_id: int | None
) -> ActionResult:
    form = {
        endpoints.FIELD_TECHNOLOGY_ID: tech.id,
        endpoints.FIELD_AMOUNT: amount,
        endpoints.FIELD_MODE: mode,
    }
    response = await client.post_action(
        endpoints.SCHEDULE_ENTRY.page,
        endpoints.SCHEDULE_ENTRY.component,
        endpoints.SCHEDULE_ENTRY.action or "",
        form,
        query=endpoints.SCHEDULE_ENTRY.query(),
        planet_id=planet_id,
    )
    return _to_result(response)


async def _build_units(
    client: GameClient,
    details: TechDetailsReader,
    tech: Tech,
    amount: int,
    planet_id: int | None,
) -> ActionResult:
    if amount < 1:
        raise ValueError(f"amount must be >= 1, got {amount}")
    info = await details(tech, planet_id=planet_id)
    clamped = min(amount, info.max_buildable)
    if clamped < 1:
        return ActionResult(
            ok=False, message=f"cannot build any {tech.name} right now (max buildable is 0)"
        )
    return await _schedule(client, tech, clamped, endpoints.MODE_BUILD, planet_id)


async def build_building(
    client: GameClient, catalog: Catalog, building: str | TechId, *, planet_id: int | None = None
) -> ActionResult:
    """Queue the next level of a supplies/facilities building (category BUILDING)."""
    tech = _resolve(catalog, building, TechCategory.BUILDING)
    return await _schedule(client, tech, endpoints.DEFAULT_AMOUNT, endpoints.MODE_BUILD, planet_id)


async def research(
    client: GameClient, catalog: Catalog, technology: str | TechId, *, planet_id: int | None = None
) -> ActionResult:
    """Queue the next level of a research (category RESEARCH)."""
    tech = _resolve(catalog, technology, TechCategory.RESEARCH)
    return await _schedule(client, tech, endpoints.DEFAULT_AMOUNT, endpoints.MODE_BUILD, planet_id)


async def build_ship(
    client: GameClient,
    catalog: Catalog,
    details: TechDetailsReader,
    ship: str | TechId,
    amount: int,
    *,
    planet_id: int | None = None,
) -> ActionResult:
    """Queue `amount` ships (category SHIP), clamped to max_buildable. `amount` must be >= 1."""
    tech = _resolve(catalog, ship, TechCategory.SHIP)
    return await _build_units(client, details, tech, amount, planet_id)


async def build_defense(
    client: GameClient,
    catalog: Catalog,
    details: TechDetailsReader,
    defense: str | TechId,
    amount: int,
    *,
    planet_id: int | None = None,
) -> ActionResult:
    """Queue `amount` defense units or missiles (category DEFENSE), clamped to max_buildable."""
    tech = _resolve(catalog, defense, TechCategory.DEFENSE)
    return await _build_units(client, details, tech, amount, planet_id)


async def build_lf_building(
    client: GameClient, catalog: Catalog, building: str | TechId, *, planet_id: int | None = None
) -> ActionResult:
    """Queue the next level of a lifeform building (category LF_BUILDING)."""
    tech = _resolve(catalog, building, TechCategory.LF_BUILDING)
    return await _schedule(client, tech, endpoints.DEFAULT_AMOUNT, endpoints.MODE_BUILD, planet_id)


async def demolish(
    client: GameClient, catalog: Catalog, building: str | TechId, *, planet_id: int | None = None
) -> ActionResult:
    """Queue the demolition of one level (`mode=3`) of a BUILDING or LF_BUILDING."""
    tech = _resolve(catalog, building, TechCategory.BUILDING, TechCategory.LF_BUILDING)
    return await _schedule(
        client, tech, endpoints.DEFAULT_AMOUNT, endpoints.MODE_DEMOLISH, planet_id
    )


async def cancel(
    client: GameClient,
    catalog: Catalog,
    tech: str | TechId,
    list_id: int,
    *,
    planet_id: int | None = None,
) -> ActionResult:
    """Cancel a queued entry (`cancelEntry`). `list_id` is the id of the queue entry as shown in
    the queue markup; any category."""
    resolved = catalog.resolve(tech)
    form = {endpoints.FIELD_TECHNOLOGY_ID: resolved.id, endpoints.FIELD_LIST_ID: list_id}
    response = await client.post_action(
        endpoints.CANCEL_ENTRY.page,
        endpoints.CANCEL_ENTRY.component,
        endpoints.CANCEL_ENTRY.action or "",
        form,
        query=endpoints.CANCEL_ENTRY.query(),
        planet_id=planet_id,
    )
    return _to_result(response)

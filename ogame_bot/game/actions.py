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

Error policy: a `GameActionError` from the action POST propagates (see `_calls`); a clamp to 0 is
the only case that returns a not-ok result.
"""

from dataclasses import dataclass, replace

from ogame_bot.game import endpoints
from ogame_bot.game._calls import post_endpoint, to_result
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


@dataclass(frozen=True)
class _Entry:
    """One scheduleEntry request: what to queue, how many, in which mode."""

    tech: Tech
    amount: int = endpoints.DEFAULT_AMOUNT
    mode: int = endpoints.MODE_BUILD


async def _schedule(client: GameClient, entry: _Entry, planet_id: int | None) -> ActionResult:
    form = {
        endpoints.FIELD_TECHNOLOGY_ID: entry.tech.id,
        endpoints.FIELD_AMOUNT: entry.amount,
        endpoints.FIELD_MODE: entry.mode,
    }
    response = await post_endpoint(client, endpoints.SCHEDULE_ENTRY, form, planet_id=planet_id)
    return to_result(response)


async def _build_units(
    client: GameClient, details: TechDetailsReader, entry: _Entry, planet_id: int | None
) -> ActionResult:
    if entry.amount < 1:
        raise ValueError(f"amount must be >= 1, got {entry.amount}")
    info = await details(entry.tech, planet_id=planet_id)
    clamped = min(entry.amount, info.max_buildable)
    if clamped < 1:
        return ActionResult(
            ok=False, message=f"cannot build any {entry.tech.name} right now (max buildable is 0)"
        )
    return await _schedule(client, replace(entry, amount=clamped), planet_id)


async def build_building(
    client: GameClient, catalog: Catalog, building: str | TechId, *, planet_id: int | None = None
) -> ActionResult:
    """Queue the next level of a supplies/facilities building (category BUILDING)."""
    tech = _resolve(catalog, building, TechCategory.BUILDING)
    return await _schedule(client, _Entry(tech), planet_id)


async def research(
    client: GameClient, catalog: Catalog, technology: str | TechId, *, planet_id: int | None = None
) -> ActionResult:
    """Queue the next level of a research (category RESEARCH)."""
    tech = _resolve(catalog, technology, TechCategory.RESEARCH)
    return await _schedule(client, _Entry(tech), planet_id)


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
    return await _build_units(client, details, _Entry(tech, amount), planet_id)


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
    return await _build_units(client, details, _Entry(tech, amount), planet_id)


async def build_lf_building(
    client: GameClient, catalog: Catalog, building: str | TechId, *, planet_id: int | None = None
) -> ActionResult:
    """Queue the next level of a lifeform building (category LF_BUILDING)."""
    tech = _resolve(catalog, building, TechCategory.LF_BUILDING)
    return await _schedule(client, _Entry(tech), planet_id)


async def demolish(
    client: GameClient, catalog: Catalog, building: str | TechId, *, planet_id: int | None = None
) -> ActionResult:
    """Queue the demolition of one level (`mode=3`) of a BUILDING or LF_BUILDING."""
    tech = _resolve(catalog, building, TechCategory.BUILDING, TechCategory.LF_BUILDING)
    return await _schedule(client, _Entry(tech, mode=endpoints.MODE_DEMOLISH), planet_id)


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
    response = await post_endpoint(client, endpoints.CANCEL_ENTRY, form, planet_id=planet_id)
    return to_result(response)

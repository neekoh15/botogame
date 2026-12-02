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
clamped amount is 0 the call raises `GameActionError` without POSTing.
Buildings, research and lifeform buildings are always queued one level at a time
(amount 1). `planet_id` None = the selected planet.
"""

from ogame_bot.game.contracts import (
    ActionResult,
    Catalog,
    GameClient,
    TechDetailsReader,
    TechId,
)


async def build_building(
    client: GameClient, catalog: Catalog, building: str | TechId, *, planet_id: int | None = None
) -> ActionResult:
    """Queue the next level of a supplies/facilities building (category BUILDING)."""
    raise NotImplementedError


async def research(
    client: GameClient, catalog: Catalog, technology: str | TechId, *, planet_id: int | None = None
) -> ActionResult:
    """Queue the next level of a research (category RESEARCH)."""
    raise NotImplementedError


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
    raise NotImplementedError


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
    raise NotImplementedError


async def build_lf_building(
    client: GameClient, catalog: Catalog, building: str | TechId, *, planet_id: int | None = None
) -> ActionResult:
    """Queue the next level of a lifeform building (category LF_BUILDING)."""
    raise NotImplementedError


async def demolish(
    client: GameClient, catalog: Catalog, building: str | TechId, *, planet_id: int | None = None
) -> ActionResult:
    """Queue the demolition of one level (`mode=3`) of a BUILDING or LF_BUILDING."""
    raise NotImplementedError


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
    raise NotImplementedError

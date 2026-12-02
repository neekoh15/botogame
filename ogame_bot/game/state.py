"""Read-only game state: resources, technology lists, technology details, event counts.

No function here changes game state. All take an injected `GameClient` (and `Catalog` where
technologies are resolved) and an optional `planet_id` (None = the selected planet).
"""

from ogame_bot.game.contracts import (
    Catalog,
    EventCounts,
    FleetEvent,
    GameClient,
    Resources,
    Tech,
    TechCategory,
    TechDetails,
    TechState,
)


async def get_resources(client: GameClient, *, planet_id: int | None = None) -> Resources:
    """Current resources of the planet via `endpoints.FETCH_RESOURCES`.

    Maps `resources.<name>.amount` to `Resources` (energy from the `energy` entry; food and
    population stay None when the game omits them).
    """
    raise NotImplementedError


async def get_tech_states(
    client: GameClient,
    catalog: Catalog,
    category: TechCategory,
    *,
    planet_id: int | None = None,
) -> list[TechState]:
    """Level or amount and status of every tech of `category`.

    Fetches each page in `endpoints.CATEGORY_COMPONENTS[category]` with `get_html` and parses
    `li.technology[data-technology][data-status]` with its `.level` / `.amount` `data-value`.
    Status mapping: on -> AVAILABLE, disabled -> INSUFFICIENT_RESOURCES, off ->
    REQUIREMENTS_NOT_MET. Techs the page lists but the catalog lacks are skipped; only techs of
    `category` are returned.
    """
    raise NotImplementedError


async def get_tech_details(
    client: GameClient, tech: Tech, *, planet_id: int | None = None
) -> TechDetails:
    """Cost per unit/level and `max_buildable` from `endpoints.TECH_DETAILS` (`technology=<id>`).

    Parses `.costs li.resource[data-value]` (metal, crystal, deuterium, energy) and
    `input#build_amount[max]` (0 when the input is absent, e.g. requirements not met).
    """
    raise NotImplementedError


async def get_event_counts(client: GameClient) -> EventCounts:
    """Hostile, neutral and friendly fleet counts from `endpoints.FETCH_EVENT_BOX`."""
    raise NotImplementedError


async def get_fleet_events(client: GameClient) -> list[FleetEvent]:
    """Fleet movements from `endpoints.CATCH_EVENTS` (`content.eventlist` HTML), own and foreign.

    Rows with an unparseable fleet id are skipped. Source of the ids `fleet.recall_fleet` takes.
    """
    raise NotImplementedError

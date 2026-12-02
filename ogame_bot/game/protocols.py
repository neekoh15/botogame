"""Interfaces the game-layer modules depend on (injected, never instantiated inside logic)."""

from typing import Any, Protocol, runtime_checkable

from ogame_bot.game.models import QueryParams, Tech, TechCategory, TechDetails


@runtime_checkable
class GameClient(Protocol):
    """Authenticated access to the game's HTTP endpoints from inside the logged-in page.

    URL shape: `index.php?page=<page_name>&component=<component>&action=<action>&<query>`.

    Planet selection: `planet_id` is the game's planet id. When not None the client adds
    `cp=<planet_id>` to the URL (and may also add `planetId` to a POST form where the game
    accepts it; the first live run confirms whether that is needed); None means the planet the
    session currently has selected. Callers never put `cp` or `planetId` in `params`/`form`.

    Token semantics:
    a) The token source is `window.token`, read from the page when the client starts and after
       every `get_html` (navigation).
    b) Any JSON response carrying `newAjaxToken`, from GET or POST, replaces the stored token.
    c) A response is a success when `success is True` or `status == "success"`; an absent
       `status` is fine when `success` is true, and a response with neither `success` nor
       `status` and no `errors` is a success (plain GET reads). Anything else raises
       `GameActionError` with `errors[0].message` (the whole response is in `.raw`).
    d) If the response shows an invalid or expired token (or is not JSON, e.g. a redirect to
       the login), the client re-reads `window.token` from the page. A GET is then retried once
       (it is idempotent). A POST is retried once only when the game explicitly rejected the
       token (the action did not run); on a non-JSON reply the action may have run, so the POST
       is not re-sent and `TokenError` is raised. A retry that still fails raises `TokenError`.

    Serialization and session: the client holds the session lock for each request, so token use
    is serialized; one call is one locked request/response. It never calls `ensure_session`; the
    caller (bot loop) ensures the session before a batch and, on `TokenError` or a closed page,
    ensures it again and retries.
    """

    async def get_json(
        self,
        page_name: str,
        component: str,
        action: str,
        params: QueryParams | None = None,
        *,
        planet_id: int | None = None,
    ) -> dict[str, Any]:
        """GET an endpoint and return the decoded JSON.

        `params` are extra query parameters, including fixed flags such as `asJson=1` or
        `ajax=1`. Token and failure rules as in the class docstring.
        """
        ...

    async def get_html(
        self,
        component: str,
        params: QueryParams | None = None,
        *,
        planet_id: int | None = None,
    ) -> str:
        """GET `page=ingame&component=<component>` and return the page HTML (list markup)."""
        ...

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
        """POST a form to an action endpoint and return the decoded JSON.

        The client injects the `token` field into `form`. `query` holds the fixed URL flags
        (e.g. `asJson=1`). Token and failure rules as in the class docstring.
        """
        ...


@runtime_checkable
class Catalog(Protocol):
    """Lookup of the technology catalog (loaded from the bundled data file)."""

    def resolve(self, ref: str | int) -> Tech:
        """Return the Tech for an id, css key, or English/Spanish display name or alias.

        Strings match case- and accent-insensitively; numeric strings count as ids.
        Raises `UnknownTechError` (with close matches in the message) when nothing matches.
        """
        ...

    def by_category(self, category: TechCategory) -> list[Tech]:
        """All techs of a category, in catalog order."""
        ...

    def all(self) -> list[Tech]:
        """Every tech in the catalog."""
        ...


class TechDetailsReader(Protocol):
    """Reads a technology's details; lets `actions` clamp amounts without importing `state`.

    `state.get_tech_details` partially applied with the client satisfies it, e.g.
    `functools.partial(state.get_tech_details, client)`.
    """

    async def __call__(self, tech: Tech, *, planet_id: int | None = None) -> TechDetails:
        """Details (cost per unit, max buildable) of `tech` on the selected planet."""
        ...

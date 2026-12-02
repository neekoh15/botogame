"""GameClient backed by the logged-in Playwright page: requests are in-page `fetch` calls."""

import asyncio
from typing import Any

from playwright.async_api import Page

from ogame_bot.game.contracts import QueryParams


class PageGameClient:
    """Implements `GameClient` by running `fetch` inside the game page.

    Running the request in the page reuses the real cookies and headers, so the bot never
    builds them. Responsibilities:
    - Build URLs `<base_url>/game/index.php?page=..&component=..&action=..` (+ `cp=<planet_id>`
      when given, + query params); `base_url` is the universe origin from config.
    - Keep the token: read the page's global `token` when none is stored (`TokenError` if absent),
      inject it as the `token` form field on POST, replace it with each response's
      `newAjaxToken`, and re-read it after the page navigates.
    - Hold `lock` (the SessionManager lock) for each call, so requests never interleave.
    - Raise `GameActionError` on failure responses (see `GameClient.post_action`).
    - Never log the token value.
    """

    def __init__(self, page: Page, lock: asyncio.Lock, base_url: str) -> None:
        self._page = page
        self._lock = lock
        self._base_url = base_url

    async def get_json(
        self,
        page_name: str,
        component: str,
        action: str,
        params: QueryParams | None = None,
        *,
        planet_id: int | None = None,
    ) -> dict[str, Any]:
        """See `GameClient.get_json`."""
        raise NotImplementedError

    async def get_html(
        self,
        component: str,
        params: QueryParams | None = None,
        *,
        planet_id: int | None = None,
    ) -> str:
        """See `GameClient.get_html`."""
        raise NotImplementedError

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
        """See `GameClient.post_action`."""
        raise NotImplementedError

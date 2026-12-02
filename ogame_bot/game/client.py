"""GameClient backed by the logged-in Playwright page: requests are in-page `fetch` calls."""

import asyncio
from collections.abc import Callable
from typing import Any

from playwright.async_api import Page

from ogame_bot.game.contracts import QueryParams


class PageGameClient:
    """Implements `GameClient` by running `fetch` inside the game page.

    Running the request in the page reuses the real cookies and headers, so the bot never
    builds them. Responsibilities:
    - Build URLs `<base_url>/game/index.php?page=..&component=..&action=..` (+ `cp=<planet_id>`
      when given, + query params); `base_url` is the universe origin from config.
    - Inject the stored token as the `token` form field on POST.
    - Acquire `lock` (the SessionManager lock) per request, so token use is serialized.
    - Follow the token and failure rules in the `GameClient` docstring (read `window.token`,
      adopt `newAjaxToken`, retry once on an invalid token, then `TokenError`).
    - Never call `ensure_session`: the caller (bot loop) ensures the session before a batch and
      recovers from `TokenError` or a closed page by ensuring it again and retrying. The page is
      taken from `page_provider` on every request, so a page replaced by a relogin is picked up.
    - Never log the token value.
    """

    def __init__(
        self, page_provider: Callable[[], Page], lock: asyncio.Lock, base_url: str
    ) -> None:
        self._page_provider = page_provider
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

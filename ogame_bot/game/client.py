"""GameClient backed by the logged-in Playwright page: requests are in-page `fetch` calls."""

import asyncio
import json
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode

from playwright.async_api import Error as PlaywrightError
from playwright.async_api import Page

from ogame_bot.game.contracts import QueryParams
from ogame_bot.game.endpoints import (
    NEW_TOKEN_FIELD,
    PAGE_INGAME,
    PLANET_SELECTOR_PARAM,
    TOKEN_FIELD,
)
from ogame_bot.game.errors import GameActionError, GameError, PageNavigatedError, TokenError
from ogame_bot.gameforge import strip_query

_log = logging.getLogger(__name__)

GAME_PATH = "/game/index.php"
PLANET_ID_FORM_FIELD = "planetId"
# Switch: also send `planetId` in POST forms. The first live run confirms if `cp` is enough.
SEND_PLANET_ID_IN_FORM = False
_TOKEN_ERROR_RE = re.compile(r"token|session", re.IGNORECASE)
_READ_TOKEN_JS = "() => (typeof window.token === 'string' ? window.token : null)"
SETTLE_TIMEOUT_MS = 10_000
"""How long to wait for the page to finish a navigation the game started on its own."""
_NAVIGATION_ERROR_TEXT = "Execution context was destroyed"
FETCH_TIMEOUT_MS = 30_000
"""A request that has not answered by then is aborted, so a hung one cannot block the tick."""
_FETCH_JS = """async ({url, body, timeoutMs}) => {
  const init = {
    signal: AbortSignal.timeout(timeoutMs),
    credentials: 'same-origin',
    headers: {'X-Requested-With': 'XMLHttpRequest'},
  };
  if (body !== null) {
    init.method = 'POST';
    init.body = body;
    init.headers['Content-Type'] = 'application/x-www-form-urlencoded; charset=UTF-8';
  }
  const r = await fetch(url, init);
  return {status: r.status, text: await r.text()};
}"""


@dataclass(frozen=True)
class RawResponse:
    """What the in-page fetch hands back: HTTP status and body."""

    status: int
    text: str


def build_url(base_url: str, query: QueryParams, planet_id: int | None) -> str:
    """`<base_url>/game/index.php?<query>`, with `cp=<planet_id>` when a planet is given."""
    pairs = dict(query)
    if planet_id is not None:
        pairs[PLANET_SELECTOR_PARAM] = planet_id
    return f"{base_url.rstrip('/')}{GAME_PATH}?{urlencode(pairs)}"


def encode_form(form: QueryParams, token: str, planet_id: int | None) -> str:
    """Form-encode `form` plus the token (and `planetId` when the switch is on)."""
    fields = dict(form)
    if SEND_PLANET_ID_IN_FORM and planet_id is not None:
        fields[PLANET_ID_FORM_FIELD] = planet_id
    fields[TOKEN_FIELD] = token
    return urlencode(fields)


def parse_json_object(text: str) -> dict[str, Any] | None:
    """Decode a JSON object body; None when it is not JSON (e.g. a login page)."""
    try:
        data = json.loads(text)
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


def error_message(data: dict[str, Any]) -> str | None:
    """`errors[0].message` when the response carries a non-empty `errors` list."""
    errors = data.get("errors")
    if not isinstance(errors, list) or not errors:
        return None
    first = errors[0]
    message = first.get("message") if isinstance(first, dict) else first
    return str(message) if message else "unknown game error"


def is_success(data: dict[str, Any]) -> bool:
    """Success is `success is True` or `status == "success"`.

    Plain reads (resources, events, details) carry neither marker: they count as success unless
    they report `success: false`, another `status` or errors.
    """
    if error_message(data) is not None or data.get("success") is False:
        return False
    if data.get("success") is True:
        return True
    return data.get("status", "success") == "success"


def is_token_invalid(data: dict[str, Any]) -> bool:
    """True when the game rejected the token (an error message that mentions it)."""
    message = error_message(data)
    return message is not None and _TOKEN_ERROR_RE.search(message) is not None


def extract_new_token(data: dict[str, Any]) -> str | None:
    """The `newAjaxToken` of a response, when present."""
    token = data.get(NEW_TOKEN_FIELD)
    return token if isinstance(token, str) and token else None


def _query(page_name: str, component: str, action: str, extra: QueryParams | None) -> QueryParams:
    return {"page": page_name, "component": component, "action": action, **(extra or {})}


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
        self._token: str | None = None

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
        url = build_url(self._base_url, _query(page_name, component, action, params), planet_id)
        async with self._lock:
            return await self._json_request(url, None, planet_id)

    async def get_html(
        self,
        component: str,
        params: QueryParams | None = None,
        *,
        planet_id: int | None = None,
    ) -> str:
        """See `GameClient.get_html`."""
        query = {"page": PAGE_INGAME, "component": component, **(params or {})}
        url = build_url(self._base_url, query, planet_id)
        async with self._lock:
            response = await self._fetch_get(url)
            await self._reread_token()  # navigation: the page rendered a fresh token
        if not 200 <= response.status < 300:
            raise GameError(f"GET {strip_query(url)} answered HTTP {response.status}")
        return response.text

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
        url = build_url(self._base_url, _query(page_name, component, action, query), planet_id)
        async with self._lock:
            return await self._json_request(url, form, planet_id)

    async def _json_request(
        self, url: str, form: QueryParams | None, planet_id: int | None
    ) -> dict[str, Any]:
        """One request plus at most one retry after re-reading the token.

        A GET is idempotent, so it is retried on a non-JSON reply or a rejected token. A POST may
        have run its action even when the reply is not JSON, so it is retried only when the game
        explicitly rejected the token; otherwise the token is re-read and `TokenError` raised.
        """
        data = await self._send(url, form, planet_id)
        if data is not None and not is_token_invalid(data):
            return self._adopt(data)
        await self._reread_token()
        if data is None and form is not None:
            raise TokenError(f"non-JSON reply to POST {strip_query(url)}; not re-sent")
        _log.warning("Token rechazado o respuesta no JSON en %s; reintento", strip_query(url))
        data = await self._send(url, form, planet_id)
        if data is not None and not is_token_invalid(data):
            return self._adopt(data)
        raise TokenError(f"token missing or rejected twice for {strip_query(url)}")

    async def _send(
        self, url: str, form: QueryParams | None, planet_id: int | None
    ) -> dict[str, Any] | None:
        """Fetch once and decode the JSON object reply (None when it is not JSON)."""
        body = None
        if form is not None:
            body = encode_form(form, await self._require_token(url), planet_id)
        response = await (self._fetch(url, body) if form is not None else self._fetch_get(url))
        return parse_json_object(response.text)

    async def _require_token(self, url: str) -> str:
        if self._token is None:
            await self._reread_token()  # missing token: the page may have it by now
        if self._token is None:
            raise TokenError(f"no token available for {strip_query(url)}")
        return self._token

    def _adopt(self, data: dict[str, Any]) -> dict[str, Any]:
        """Store the rotated token, then raise `GameActionError` unless the call succeeded."""
        new_token = extract_new_token(data)
        if new_token is not None:
            self._token = new_token
        if not is_success(data):
            raise GameActionError(error_message(data) or "game reported failure", data)
        return data

    async def _reread_token(self) -> None:
        try:
            value = await self._evaluate(_READ_TOKEN_JS)
        except PageNavigatedError:
            value = await self._evaluate(_READ_TOKEN_JS)  # the page has settled by now
        self._token = value if isinstance(value, str) and value else None

    async def _fetch_get(self, url: str) -> RawResponse:
        """GET is idempotent: if the page navigated mid-request, retry once on the settled page."""
        try:
            return await self._fetch(url, None)
        except PageNavigatedError:
            _log.warning("La pagina navego durante GET %s; reintento", strip_query(url))
            return await self._fetch(url, None)

    async def _fetch(self, url: str, body: str | None) -> RawResponse:
        args = {"url": url, "body": body, "timeoutMs": FETCH_TIMEOUT_MS}
        try:
            raw = await self._evaluate(_FETCH_JS, args)
        except PageNavigatedError:
            await self._refresh_token_quietly()
            kind = "POST" if body is not None else "GET"
            outcome = "outcome uncertain" if body is not None else "request interrupted"
            raise PageNavigatedError(
                f"page navigated during {kind} {strip_query(url)}: {outcome}"
            ) from None
        return RawResponse(status=raw["status"], text=raw["text"])

    async def _refresh_token_quietly(self) -> None:
        try:
            await self._reread_token()
        except PageNavigatedError:
            self._token = None  # re-read lazily before the next POST

    async def _evaluate(self, script: str, arg: Any = None) -> Any:
        """`page.evaluate`, turning a navigation-destroyed context into `PageNavigatedError`.

        Other Playwright errors propagate unchanged. The page is given time to settle first.
        """
        page = self._page_provider()
        try:
            return await (page.evaluate(script) if arg is None else page.evaluate(script, arg))
        except PlaywrightError as exc:
            if _NAVIGATION_ERROR_TEXT not in str(exc):
                raise
        try:
            await page.wait_for_load_state("domcontentloaded", timeout=SETTLE_TIMEOUT_MS)
        except PlaywrightError:
            pass  # still loading or closed: the caller's retry decides
        raise PageNavigatedError("page navigated mid-request")

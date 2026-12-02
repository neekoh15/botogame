"""Gameforge constants and pure helpers (no browser, no network)."""

import time
from collections.abc import Mapping, Sequence
from typing import Any
from urllib.parse import urlparse

from ogame_bot.config import Universe

LOBBY_ORIGIN = "https://lobby.ogame.gameforge.com"
TOKEN_COOKIE_NAME = "gf-token-production"
TOKEN_COOKIE_DOMAIN = "gameforge.com"
ACCOUNTS_URL = f"{LOBBY_ORIGIN}/api/users/me/accounts"
LOGIN_LINK_URL = f"{LOBBY_ORIGIN}/api/users/me/loginLink"
LOGIN_LINK_CLICKED_BUTTON = "account_list"
PLAYER_NAME_SELECTOR = "#playerName"
LOBBY_JOIN_SELECTOR = "#joinGame button"


class NotAuthenticatedError(RuntimeError):
    """The Gameforge session token is missing or expired."""


class AccountNotFoundError(RuntimeError):
    """No account of the user exists in the configured universe."""


def lobby_url(lobby_lang: str) -> str:
    return f"{LOBBY_ORIGIN}/{lobby_lang}/hub"


def bearer_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def login_link_params(account_id: int | str, universe: Universe) -> dict[str, str]:
    return {
        "id": str(account_id),
        "server[language]": universe.language,
        "server[number]": str(universe.number),
        "clickedButton": LOGIN_LINK_CLICKED_BUTTON,
    }


def extract_token(cookies: Sequence[Mapping[str, Any]], now: float | None = None) -> str | None:
    """Return the Gameforge token from a Playwright cookie list, or None if absent/expired."""
    current = time.time() if now is None else now
    for cookie in cookies:
        if cookie.get("name") != TOKEN_COOKIE_NAME:
            continue
        if TOKEN_COOKIE_DOMAIN not in str(cookie.get("domain", "")):
            continue
        expires = cookie.get("expires", -1)
        if expires != -1 and expires <= current:
            continue
        value = cookie.get("value")
        if value:
            return str(value)
    return None


def select_account(accounts: Sequence[Mapping[str, Any]], universe: Universe) -> Mapping[str, Any]:
    """Pick the account whose server matches the universe's number and language."""
    for account in accounts:
        server = account.get("server") or {}
        if server.get("number") == universe.number and server.get("language") == universe.language:
            return account
    raise AccountNotFoundError(
        f"No hay ninguna cuenta en el universo {universe.label} para esta sesion de Gameforge"
    )


def strip_query(url: str) -> str:
    """Drop query string and fragment so a URL is safe to log."""
    return urlparse(url)._replace(query="", fragment="").geturl()


def is_in_game_url(url: str, universe: Universe) -> bool:
    """True when the URL belongs to the configured universe's game host."""
    return (urlparse(url).hostname or "") == universe.host

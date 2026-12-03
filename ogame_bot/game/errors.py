"""Errors raised by the game action layer."""

from collections.abc import Mapping
from typing import Any


class GameError(Exception):
    """Base class of every error raised by the game action layer."""


class GameActionError(GameError):
    """The game answered an action with a failure status or a non-empty `errors` list.

    `message` is the game's own text (`errors[0].message`), `raw` the full decoded response.
    """

    def __init__(self, message: str, raw: Mapping[str, Any] | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.raw: Mapping[str, Any] = raw or {}


class TokenError(GameError):
    """The anti-CSRF token is missing from the page or was rejected and could not be recovered."""


class PageNavigatedError(GameError):
    """The page navigated while a request was in flight (the game reloads itself on completions).

    For a POST the action may or may not have reached the server: its outcome is uncertain.
    """


class UnknownTechError(GameError):
    """The catalog cannot resolve a technology reference (id, key or name)."""

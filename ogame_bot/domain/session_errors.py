"""Failures that mean the session or page was lost, and how to log them without leaking secrets."""

from playwright.async_api import Error as PlaywrightError

from ogame_bot.game.errors import TokenError

SESSION_ERRORS = (TokenError, PlaywrightError)
"""Failures that mean the session or page was lost: re-ensure the session and retry once."""
MAX_MESSAGE_CHARS = 200


def short_message(error: BaseException) -> str:
    """First line of the error text, cut to `MAX_MESSAGE_CHARS`; never a traceback."""
    text = str(error)
    return text.splitlines()[0][:MAX_MESSAGE_CHARS] if text else ""

"""Readers of the JS vars the game inlines in its pages (`var name = value;`)."""

import json
import re
from typing import Any

from ogame_bot.game.contracts import GameError

_INT_TEMPLATE = r"\bvar\s+{name}\s*=\s*(-?\d+)\s*;"
_JSON_TEMPLATE = r"\bvar\s+{name}\s*=\s*"
_DECODER = json.JSONDecoder()


def js_int_var(html: str, name: str) -> int:
    """Integer var `name`; `GameError` when the page does not declare it."""
    match = re.search(_INT_TEMPLATE.format(name=name), html)
    if match is None:
        raise GameError(f"fleetdispatch page without the JS var {name}")
    return int(match.group(1))


def js_json_var(html: str, name: str) -> Any:
    """Var `name` holding a JSON object or array literal; `GameError` when absent or unreadable."""
    match = re.search(_JSON_TEMPLATE.format(name=name), html)
    if match is None:
        raise GameError(f"fleetdispatch page without the JS var {name}")
    try:
        value, _ = _DECODER.raw_decode(html, match.end())
    except ValueError as exc:
        raise GameError(f"unreadable JS var {name}: {exc}") from exc
    return value

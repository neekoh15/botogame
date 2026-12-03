"""Remembers orders the game accepted until their level shows up in a read."""

import logging
from dataclasses import dataclass

from ogame_bot.planner.contracts import ItemKey

logger = logging.getLogger(__name__)

DEFAULT_TTL_SECONDS = 1800.0
"""Minimum time an accepted order blocks a repeat; also the time when the duration is unknown."""
TTL_MARGIN_SECONDS = 300.0
"""Slack added to a known job duration before the guard gives up."""

GuardKey = tuple[int | None, ItemKey]
"""(planet id, item); the planet id is None for research, which is account-wide."""


@dataclass(frozen=True)
class _InFlight:
    expected_level: int
    expires_at: float


class InFlightGuard:
    """Blocks a second order for an item whose accepted order has not shown in its level yet.

    A stale read (old level, idle queue) would otherwise quote the same level again and the game
    would build the next one. The guard lifts when the read level reaches the expected one, or
    when it expires (with a warning: the order never took effect).
    """

    def __init__(self) -> None:
        self._pending: dict[GuardKey, _InFlight] = {}

    def remember(
        self, key: GuardKey, expected_level: int, now: float, duration: float | None = None
    ) -> None:
        """Record an accepted order that will bring `key` to `expected_level`."""
        ttl = DEFAULT_TTL_SECONDS
        if duration is not None:
            ttl = max(ttl, duration + TTL_MARGIN_SECONDS)
        self._pending[key] = _InFlight(expected_level, now + ttl)

    def blocks(self, key: GuardKey, read_level: int, now: float) -> bool:
        """True while an accepted order for `key` is still unseen in `read_level`."""
        flight = self._pending.get(key)
        if flight is None:
            return False
        if read_level >= flight.expected_level:
            del self._pending[key]
            return False
        if now >= flight.expires_at:
            logger.warning(
                "%s: order expected level %d never showed (still %d); guard expired",
                key[1],
                flight.expected_level,
                read_level,
            )
            del self._pending[key]
            return False
        return True

"""The share of each planet's production that cargo may spend while it has priority, so the
paths keep advancing. In memory only: a restart starts every budget at 0."""

from typing import Final

from ogame_bot.planner.states import Amounts

BUDGET_CLAMP_SECONDS: Final = 6 * 3600
"""A budget never holds more than this many seconds of the share of production."""


class CargoBudget:
    """Per planet, `share` of what it produced since last seen, per resource."""

    def __init__(self, share: float) -> None:
        self._share = share
        self._budget: dict[int, Amounts] = {}
        self._seen: dict[int, float] = {}

    def accrue(self, planet_id: int, rate: Amounts, now: float) -> None:
        """Add `share * rate * elapsed` (rate per second), clamped to 6 h of it. The first
        sighting of a planet accrues nothing."""
        last = self._seen.get(planet_id)
        self._seen[planet_id] = now
        if last is None:
            self._budget.setdefault(planet_id, Amounts())
            return
        per_second = _scale(rate, self._share)
        grown = self._budget.get(planet_id, Amounts()) + _scale(per_second, max(0.0, now - last))
        self._budget[planet_id] = _lower(grown, _scale(per_second, BUDGET_CLAMP_SECONDS))

    def available(self, planet_id: int, stock: Amounts) -> Amounts:
        """What cargo may spend: the lower of `stock` and the budget, per resource."""
        return _lower(stock, self._budget.get(planet_id, Amounts()))

    def spend(self, planet_id: int, cost: Amounts) -> None:
        """Take what an order cost out of the budget."""
        left = self._budget.get(planet_id, Amounts()) - cost
        self._budget[planet_id] = _lower(left, left, floor=True)


def _scale(amounts: Amounts, factor: float) -> Amounts:
    return Amounts(amounts.metal * factor, amounts.crystal * factor, amounts.deuterium * factor)


def _lower(a: Amounts, b: Amounts, *, floor: bool = False) -> Amounts:
    """Per resource the lower of `a` and `b`; with `floor`, never below 0."""
    lowest = Amounts(
        min(a.metal, b.metal), min(a.crystal, b.crystal), min(a.deuterium, b.deuterium)
    )
    if not floor:
        return lowest
    return Amounts(max(0.0, lowest.metal), max(0.0, lowest.crystal), max(0.0, lowest.deuterium))

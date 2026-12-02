"""Resource accumulation over time: the arithmetic under every projection."""

from ogame_bot.planner.states import Amounts


def advance(
    stock: Amounts, rate: Amounts, seconds: float, capacity: Amounts | None = None
) -> Amounts:
    """Stock after `seconds` at `rate` per second.

    Each component grows linearly and is capped at the matching `capacity` component when given;
    a stock already above capacity is left as is (production stops, nothing is removed).
    ValueError when `seconds < 0`.
    """
    raise NotImplementedError


def seconds_to_afford(
    stock: Amounts, rate: Amounts, cost: Amounts, capacity: Amounts | None = None
) -> float | None:
    """Seconds until `stock` grows to cover `cost` at `rate` per second.

    0.0 when it already covers it (within `Amounts.covers`). None when it never will: a
    component with a shortfall and a rate of zero (or less), or a cost above `capacity`.
    """
    raise NotImplementedError

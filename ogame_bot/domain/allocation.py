"""Pure math of the cargo allocation: the reserve for the paths, the expedition saturation cap
and how many ships fit in both. No I/O; `standing.py` feeds it the observed state."""

import math
from dataclasses import dataclass, field
from typing import Final

from ogame_bot.domain.ship_keys import CARGO_LARGE, CARGO_SMALL
from ogame_bot.planner.contracts import Amounts

DEFAULT_TOP_SCORE: Final = 178_000_000
DEFAULT_CARGO_MARGIN: Final = 0.1
CARGO_HYPERSPACE_BONUS: Final = 0.05
"""Extra cargo per Hyperspace Technology level, as a fraction of the base (serverData: 5 %)."""
PATHFINDER_FIND_FACTOR: Final = 2
"""Expedition finds double when at least one pathfinder is in the fleet."""
DEFAULT_MAX_PER_ORDER: Final = {CARGO_SMALL: 200, CARGO_LARGE: 100}
"""Most ships of a cargo type in one shipyard order (one queue entry)."""
CRYSTAL_DIVISOR: Final = 2
DEUTERIUM_DIVISOR: Final = 3
_EPSILON = 1e-6

# (exclusive upper bound of the top-1 score, base max find in metal), ascending.
_BASE_CAP_TIERS: Final = (
    (10_000, 40_000),
    (100_000, 500_000),
    (1_000_000, 1_200_000),
    (5_000_000, 1_800_000),
    (25_000_000, 2_400_000),
    (50_000_000, 3_000_000),
    (75_000_000, 3_600_000),
    (100_000_000, 4_200_000),
)
_TOP_BASE_CAP: Final = 5_000_000


@dataclass(frozen=True)
class SinkTarget:
    """A shipyard sink: keep `amount` of ship `key` on each planet, filled in list order."""

    key: str
    amount: int


@dataclass(frozen=True)
class AllocationConfig:
    """The `[allocation]` table of `account.toml`. Defaults apply when it is absent.

    `top_score` is the universe's top-1 score (sets the expedition find tier);
    `cargo_margin` is the fraction of spare cargo capacity above the expected max find;
    `max_find_override`, when set, replaces the computed metal max find of one expedition;
    `cargo_first` makes cargo ships the top spending priority (full stock, before the paths)
    until the cargo cap is reached; `cargo_share` (0 < x <= 1) limits that spending to a share
    of each planet's production (1 = the whole stock); `max_per_order` caps the ships of one
    cargo order by key.
    """

    top_score: int = DEFAULT_TOP_SCORE
    cargo_margin: float = DEFAULT_CARGO_MARGIN
    max_find_override: int | None = None
    shipyard_sinks: tuple[SinkTarget, ...] = ()
    cargo_first: bool = False
    cargo_share: float = 1.0
    max_per_order: dict[str, int] = field(default_factory=lambda: dict(DEFAULT_MAX_PER_ORDER))


def base_cap(top_score: int) -> int:
    """Base max find (metal) for a universe whose top-1 player has `top_score` points."""
    for bound, cap in _BASE_CAP_TIERS:
        if top_score < bound:
            return cap
    return _TOP_BASE_CAP


def max_find_total(
    config: AllocationConfig, economy_speed: float, class_bonus: float, has_pathfinder: bool
) -> float:
    """Metal-equivalent of the biggest find of one expedition: metal + crystal + deuterium
    (crystal is metal/2, deuterium metal/3). `class_bonus` is 0.5 for a Discoverer, else 0;
    `has_pathfinder` doubles the computed find (an override is taken as it is)."""
    metal = config.max_find_override
    if metal is None:
        metal = base_cap(config.top_score) * economy_speed * (1 + class_bonus)
        if has_pathfinder:
            metal *= PATHFINDER_FIND_FACTOR
    return metal * (1 + 1 / CRYSTAL_DIVISOR + 1 / DEUTERIUM_DIVISOR)


def ship_capacity(base_cargo: int, hyperspace_level: int) -> int:
    """Cargo of one ship: the base plus 5 % of it per Hyperspace Technology level, floored."""
    return math.floor(base_cargo * (1 + CARGO_HYPERSPACE_BONUS * hyperspace_level) + _EPSILON)


def target_capacity(slots: int, max_find: float, margin: float) -> float:
    """Total cargo capacity at which the account stops building cargo."""
    return slots * max_find * (1 + margin)


def ships_to_cap(owned_capacity: float, target: float, per_ship: int) -> int:
    """Whole ships that fit under `target` on top of `owned_capacity`: never overshoots it, so
    it is 0 at or above the target and once less than one ship is missing."""
    if per_ship < 1 or owned_capacity >= target:
        return 0
    return math.floor((target - owned_capacity) / per_ship + _EPSILON)


def surplus(stock: Amounts, reserve: Amounts) -> Amounts:
    """`stock` minus `reserve` per resource, floored at 0."""
    return Amounts(
        max(0.0, stock.metal - reserve.metal),
        max(0.0, stock.crystal - reserve.crystal),
        max(0.0, stock.deuterium - reserve.deuterium),
    )

"""Validates the formulas against what the live game reports, so wrong rules show up early."""

from collections.abc import Sequence
from dataclasses import dataclass, field

from ogame_bot.planner.specs import GameRules, ItemKey
from ogame_bot.planner.states import Amounts, Snapshot

DEFAULT_COST_TOLERANCE = 0.0
DEFAULT_DURATION_TOLERANCE = 0.02


@dataclass(frozen=True)
class Observation:
    """What the game showed for one next-level (or batch) of an item on a planet.

    `planet_id` is the planet whose queue runs it (the lab planet for research). `duration` is
    seconds, or None when the game did not show one.
    """

    item: ItemKey
    level_or_amount: int
    planet_id: int
    cost: Amounts
    duration: float | None = None


@dataclass(frozen=True)
class Tolerance:
    """How far the model may be from an observation. `cost` is an absolute amount per component
    (0 = exact); `duration` is a fraction of the observed duration."""

    cost: float = DEFAULT_COST_TOLERANCE
    duration: float = DEFAULT_DURATION_TOLERANCE


@dataclass(frozen=True)
class Discrepancy:
    """One observation the model got wrong. `field` is "metal", "crystal", "deuterium" or
    "duration"; `expected` is the model's value and `observed` the game's."""

    observation: Observation
    field: str
    expected: float
    observed: float


@dataclass(frozen=True)
class ValidationReport:
    """Result of `validate`: how many observations were checked and the mismatches found."""

    checked: int = 0
    discrepancies: tuple[Discrepancy, ...] = field(default_factory=tuple)

    @property
    def ok(self) -> bool:
        """True when no discrepancy was found."""
        return not self.discrepancies


def validate(
    rules: GameRules,
    snapshot: Snapshot,
    observations: Sequence[Observation],
    tolerance: Tolerance = Tolerance(),  # noqa: B008 - frozen dataclass, safe as a default
) -> ValidationReport:
    """Compare each observation with `cost_at`/`units_cost` and `duration_seconds` computed from
    `snapshot` (levels visible to the observation's planet) and report every field outside
    `tolerance`. UnknownItemError when an observation names an item not in the rules."""
    raise NotImplementedError

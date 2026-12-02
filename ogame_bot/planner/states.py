"""Observed state of the account: amounts, planets, queues and the snapshot that bundles them."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum

from ogame_bot.game.models import Cost, TechCategory
from ogame_bot.planner.specs import ItemKey, PlanetParams, PlayerClass

COVERS_EPSILON = 1e-6
"""Float tolerance of `Amounts.covers`, so a stock that reaches a cost exactly is not refused."""


class QueueKind(StrEnum):
    """The three independent build queues. Research is account-wide, the others per planet."""

    BUILDING = "building"
    RESEARCH = "research"
    SHIPYARD = "shipyard"


DEFAULT_HEAD_ORDER = (QueueKind.RESEARCH, QueueKind.BUILDING, QueueKind.SHIPYARD)
"""Default order startable queue heads are taken in when they compete for the same stock."""

_QUEUE_BY_CATEGORY = {
    TechCategory.BUILDING: QueueKind.BUILDING,
    TechCategory.LF_BUILDING: QueueKind.BUILDING,
    TechCategory.RESEARCH: QueueKind.RESEARCH,
    TechCategory.LF_RESEARCH: QueueKind.RESEARCH,
    TechCategory.SHIP: QueueKind.SHIPYARD,
    TechCategory.DEFENSE: QueueKind.SHIPYARD,
}


def queue_of(category: TechCategory) -> QueueKind:
    """The queue an item of `category` goes into; ValueError for a category with no queue."""
    try:
        return _QUEUE_BY_CATEGORY[category]
    except KeyError:
        raise ValueError(f"no queue for category {category!r}") from None


@dataclass(frozen=True)
class Amounts:
    """Metal, crystal and deuterium as floats (stock, income per second, costs in a projection).

    Supports `+`, `-` (components may go negative, which is how a shortfall is expressed) and
    `scale`. Energy is not an amount: it is a balance, handled by the production formulas.
    """

    metal: float = 0.0
    crystal: float = 0.0
    deuterium: float = 0.0

    @classmethod
    def of(cls, cost: Cost) -> "Amounts":
        """The metal/crystal/deuterium of a game `Cost` (energy dropped)."""
        return cls(float(cost.metal), float(cost.crystal), float(cost.deuterium))

    def __add__(self, other: "Amounts") -> "Amounts":
        return Amounts(
            self.metal + other.metal,
            self.crystal + other.crystal,
            self.deuterium + other.deuterium,
        )

    def __sub__(self, other: "Amounts") -> "Amounts":
        return Amounts(
            self.metal - other.metal,
            self.crystal - other.crystal,
            self.deuterium - other.deuterium,
        )

    def scale(self, factor: float) -> "Amounts":
        """Every component times `factor` (e.g. income per second times seconds)."""
        return Amounts(self.metal * factor, self.crystal * factor, self.deuterium * factor)

    def covers(self, other: "Amounts") -> bool:
        """True if each component is at least the one of `other` (within `COVERS_EPSILON`)."""
        return (
            self.metal >= other.metal - COVERS_EPSILON
            and self.crystal >= other.crystal - COVERS_EPSILON
            and self.deuterium >= other.deuterium - COVERS_EPSILON
        )


@dataclass(frozen=True)
class AccountState:
    """Account-wide facts: player class and research levels (research is shared by planets)."""

    player_class: PlayerClass
    research: Mapping[ItemKey, int] = field(default_factory=dict)


@dataclass(frozen=True)
class PlanetState:
    """One planet: fixed params, building levels, unit counts and current stock."""

    planet_id: int
    params: PlanetParams
    buildings: Mapping[ItemKey, int] = field(default_factory=dict)
    units: Mapping[ItemKey, int] = field(default_factory=dict)
    stock: Amounts = field(default_factory=Amounts)


def levels_of(account: AccountState, planet: PlanetState) -> dict[ItemKey, int]:
    """Levels visible to a planet: account research plus its buildings and units.

    A key of the planet wins over the account's if both define it (no overlap in the catalog).
    """
    return {**account.research, **planet.buildings, **planet.units}


@dataclass(frozen=True)
class QueuedJob:
    """A job the game is already running. `finishes_in` is seconds from the snapshot time.

    `planet_id` is the planet whose queue runs it; research jobs carry the lab planet's id.
    """

    queue: QueueKind
    planet_id: int
    item: ItemKey
    level_or_amount: int
    finishes_in: float


@dataclass(frozen=True)
class Snapshot:
    """The world at `taken_at` (epoch seconds). Research runs and is paid at `research_planet_id`.

    Raises ValueError when planet ids repeat or `research_planet_id` is not among the planets.
    """

    taken_at: float
    account: AccountState
    planets: tuple[PlanetState, ...]
    research_planet_id: int
    queued: tuple[QueuedJob, ...] = ()

    def __post_init__(self) -> None:
        ids = [p.planet_id for p in self.planets]
        if len(set(ids)) != len(ids):
            raise ValueError(f"duplicate planet ids: {ids}")
        if self.research_planet_id not in ids:
            raise ValueError(f"research_planet_id {self.research_planet_id} is not in {ids}")

    def planet(self, planet_id: int) -> PlanetState:
        """The planet with that id; ValueError if absent."""
        for planet in self.planets:
            if planet.planet_id == planet_id:
                return planet
        raise ValueError(f"unknown planet id: {planet_id}")

    def levels_for(self, planet_id: int) -> dict[ItemKey, int]:
        """Levels visible to that planet: account research plus its buildings and units.

        This is the map requirements are checked against. A key of the planet wins over the
        account's if both define it (keys do not overlap in the real catalog).
        """
        return levels_of(self.account, self.planet(planet_id))

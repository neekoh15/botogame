"""Value types of the game action layer. Pure data and validation, no I/O."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import IntEnum, StrEnum
from typing import Any

TechId = int
"""Numeric OGame technology id (e.g. 1 = Metal Mine, 202 = Small Cargo, 11101 = lifeform tech)."""

QueryParams = Mapping[str, str | int]
"""Query or form parameters; values are sent as strings."""

SPEED_MIN_PERCENT = 10
SPEED_MAX_PERCENT = 100
SPEED_STEP_PERCENT = 10
MAX_POSITION = 16
"""Positions per system; a constant of the game, not of the universe."""
MIN_HOLDING_HOURS = 1


class TechCategory(StrEnum):
    """Kind of technology. Decides which game page lists it and how it is queued."""

    BUILDING = "building"  # supplies + facilities
    RESEARCH = "research"
    SHIP = "ship"  # shipyard, includes solar satellite and crawler
    DEFENSE = "defense"  # defenses, includes missiles
    LF_BUILDING = "lf_building"
    LF_RESEARCH = "lf_research"


class TechStatus(StrEnum):
    """Whether a technology can be queued right now (from the list markup `data-status`)."""

    AVAILABLE = "available"  # markup "on"
    INSUFFICIENT_RESOURCES = "insufficient_resources"  # markup "disabled"
    REQUIREMENTS_NOT_MET = "requirements_not_met"  # markup "off"
    IN_PROGRESS = "in_progress"  # markup "active": under construction; level is the CURRENT one


@dataclass(frozen=True)
class Tech:
    """One entry of the technology catalog.

    `key` is the css class name used by the game markup (e.g. "metalMine", "transporterSmall").
    `page` is the game component whose list shows it (e.g. "supplies", "facilities", "research",
    "shipyard", "defenses", "lfbuildings", "lfresearch").
    """

    id: TechId
    key: str
    name: str
    category: TechCategory
    page: str


@dataclass(frozen=True)
class Cost:
    """Price of ONE unit (ship, defense) or of the NEXT level (building, research)."""

    metal: int = 0
    crystal: int = 0
    deuterium: int = 0
    energy: int = 0

    def times(self, amount: int) -> "Cost":
        """Total cost of `amount` units (energy scales too)."""
        return Cost(
            self.metal * amount,
            self.crystal * amount,
            self.deuterium * amount,
            self.energy * amount,
        )


@dataclass(frozen=True)
class PerResource:
    """One number per tradable resource (a storage capacity, or a production per second)."""

    metal: float = 0.0
    crystal: float = 0.0
    deuterium: float = 0.0


@dataclass(frozen=True)
class Resources:
    """What a planet holds (or what a fleet carries). Optional resources are None when unknown.

    `storage` is the capacity of each store and `production` the income per second, both
    None when the game did not report them.
    """

    metal: int = 0
    crystal: int = 0
    deuterium: int = 0
    energy: int = 0
    food: int | None = None
    population: int | None = None
    storage: PerResource | None = None
    production: PerResource | None = None

    def covers(self, cost: Cost) -> bool:
        """True if metal, crystal and deuterium are each at least the cost (energy ignored)."""
        return (
            self.metal >= cost.metal
            and self.crystal >= cost.crystal
            and self.deuterium >= cost.deuterium
        )


@dataclass(frozen=True)
class TechState:
    """A technology as listed on its game page.

    `level_or_amount` is the building/research level, or the ship/defense count on the planet.
    """

    tech: Tech
    level_or_amount: int
    status: TechStatus


@dataclass(frozen=True)
class TechDetails:
    """Data of the technology details panel (`technologydetails.getDetails`).

    `cost` is per unit / for the next level. `max_buildable` is the `#build_amount[max]` the game
    allows right now for the selected planet (0 when nothing can be queued).
    """

    tech: Tech
    cost: Cost
    max_buildable: int


@dataclass(frozen=True)
class EventCounts:
    """Fleet movements shown in the event box, by attitude toward the player."""

    hostile: int = 0
    neutral: int = 0
    friendly: int = 0


@dataclass(frozen=True)
class QueueEntry:
    """What one queue is building. `level_or_amount` is the TARGET level (building, research) or
    the amount (shipyard). `list_id` is the cancel id; None for the shipyard. `seconds_left` is
    the countdown of the box (the TOTAL one for the shipyard)."""

    tech_id: TechId
    level_or_amount: int
    list_id: int | None
    seconds_left: int


@dataclass(frozen=True)
class Queues:
    """The three queues of a planet; None = idle."""

    building: QueueEntry | None
    research: QueueEntry | None
    shipyard: QueueEntry | None


@dataclass(frozen=True)
class FleetStatus:
    """Fleet and expedition slots in use and available, plus the ships docked on the planet.

    `ships` holds only the types with a count above 0.
    """

    fleets_used: int
    fleets_max: int
    expeditions_used: int
    expeditions_max: int
    ships: Mapping[TechId, int]


@dataclass(frozen=True)
class ActionResult:
    """Outcome of a state-changing action. `raw` is the decoded game response (no token)."""

    ok: bool
    message: str = ""
    raw: Mapping[str, Any] = field(default_factory=dict)


class CoordsKind(IntEnum):
    """Target type; the value is the game's `type` parameter."""

    PLANET = 1
    DEBRIS = 2
    MOON = 3
    ANOMALY = 4


class Mission(IntEnum):
    """OGame mission numbers (the `mission` parameter of sendFleet)."""

    ATTACK = 1
    UNION_ATTACK = 2
    TRANSPORT = 3
    DEPLOY = 4
    HOLD = 5
    ESPIONAGE = 6
    COLONIZE = 7
    RECYCLE = 8
    DESTROY = 9
    MISSILE_ATTACK = 10
    ANOMALY_ENCOUNTER = 14
    EXPEDITION = 15


HOLDING_MISSIONS = frozenset({Mission.HOLD, Mission.EXPEDITION})
"""Missions that need a holding time (hours spent at the target)."""


@dataclass(frozen=True)
class Coords:
    """Galaxy:system:position of a target.

    Only structural checks here; the upper bounds of galaxy and system depend on the universe,
    see `UniverseLimits`.
    """

    galaxy: int
    system: int
    position: int
    kind: CoordsKind = CoordsKind.PLANET

    def __post_init__(self) -> None:
        if self.galaxy < 1 or self.system < 1:
            raise ValueError(f"galaxy and system must be >= 1, got {self}")
        if not 1 <= self.position <= MAX_POSITION:
            raise ValueError(f"position must be in 1..{MAX_POSITION}, got {self.position}")


@dataclass(frozen=True)
class UniverseLimits:
    """Universe size (from the server's public data or config, never hardcoded in logic)."""

    galaxies: int
    systems: int

    def contains(self, coords: Coords) -> bool:
        """True if the coordinates fall inside the universe."""
        return coords.galaxy <= self.galaxies and coords.system <= self.systems


@dataclass(frozen=True)
class FleetOrder:
    """A fleet to dispatch. Validated on construction.

    `ships` maps ship TechId to a positive count. `speed` is a percentage, 10..100 in steps of
    10. `cargo` is what to load (food is sent only when not None). `holding_hours` is required
    for HOLD and EXPEDITION (>= 1; the game rejects values it does not allow). `union_id` is
    required for UNION_ATTACK.
    """

    ships: Mapping[TechId, int]
    target: Coords
    mission: Mission
    speed: int = SPEED_MAX_PERCENT
    cargo: Resources = field(default_factory=Resources)
    holding_hours: int | None = None
    union_id: int | None = None

    def __post_init__(self) -> None:
        if not self.ships:
            raise ValueError("a fleet needs at least one ship")
        if any(count < 1 for count in self.ships.values()):
            raise ValueError(f"ship counts must be positive, got {dict(self.ships)}")
        valid_speed = SPEED_MIN_PERCENT <= self.speed <= SPEED_MAX_PERCENT
        if not valid_speed or self.speed % SPEED_STEP_PERCENT:
            raise ValueError(
                f"speed must be {SPEED_MIN_PERCENT}..{SPEED_MAX_PERCENT} in steps of "
                f"{SPEED_STEP_PERCENT}, got {self.speed}"
            )
        self._check_mission_fields()

    def _check_mission_fields(self) -> None:
        if self.mission in HOLDING_MISSIONS:
            if self.holding_hours is None or self.holding_hours < MIN_HOLDING_HOURS:
                raise ValueError(f"{self.mission.name} needs holding_hours >= {MIN_HOLDING_HOURS}")
        if self.mission is Mission.UNION_ATTACK and self.union_id is None:
            raise ValueError("UNION_ATTACK needs a union_id")


@dataclass(frozen=True)
class TargetCheck:
    """Answer of fleetdispatch `checkTarget` for a target and a set of ships.

    `missions` holds only the mission numbers `Mission` knows; unknown numbers are skipped.
    """

    inhabited: bool
    player_name: str | None
    is_strong: bool
    is_outlaw: bool
    missions: tuple[Mission, ...]
    raw: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class FleetEvent:
    """One fleet movement from the event list (`catchEvents`).

    `fleet_id` is the id `recall_fleet` takes. `mission` is None for a mission number `Mission`
    does not know. `origin`/`target` are None when the markup does not give them. `arrival` is
    the server epoch seconds. `is_return` marks the way back; `hostile` marks foreign fleets
    heading to the player. `target.kind` is the destination type when the parser fills it (it
    may still default to PLANET). `ship_count` is the total ships when the markup gives it.
    """

    fleet_id: int
    mission: Mission | None
    origin: Coords | None
    target: Coords | None
    arrival: int
    is_return: bool
    hostile: bool
    ship_count: int | None = None


@dataclass(frozen=True)
class EventSnapshot:
    """The event list at one moment: `server_time` (epoch s), its rows, and rows `skipped`."""

    server_time: int
    events: tuple[FleetEvent, ...]
    skipped: int = 0

"""Contract of the game action layer: types, errors and the interfaces modules depend on.

Pure definitions, no I/O. Every other module in `ogame_bot.game` imports from here, never from
a sibling implementation, so the catalog, client, state, actions and fleet modules can be built
and tested independently against `GameClient` and `Catalog`.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import IntEnum, StrEnum
from typing import Any, Protocol, runtime_checkable

TechId = int
"""Numeric OGame technology id (e.g. 1 = Metal Mine, 202 = Small Cargo, 11101 = lifeform tech)."""

QueryParams = Mapping[str, str | int]
"""Query or form parameters; values are sent as strings."""

SPEED_MIN_PERCENT = 10
SPEED_MAX_PERCENT = 100
SPEED_STEP_PERCENT = 10
MAX_POSITION = 16
"""Positions per system; a constant of the game, not of the universe."""


# --------------------------------------------------------------------------- errors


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


class UnknownTechError(GameError):
    """The catalog cannot resolve a technology reference (id, key or name)."""


# --------------------------------------------------------------------------- catalog types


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


# --------------------------------------------------------------------------- value types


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
class Resources:
    """What a planet holds (or what a fleet carries). Optional resources are None when unknown."""

    metal: int = 0
    crystal: int = 0
    deuterium: int = 0
    energy: int = 0
    food: int | None = None
    population: int | None = None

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
class ActionResult:
    """Outcome of a state-changing action. `raw` is the decoded game response (no token)."""

    ok: bool
    message: str = ""
    raw: Mapping[str, Any] = field(default_factory=dict)


# --------------------------------------------------------------------------- fleet types


class CoordsKind(IntEnum):
    """Target type; the value is the game's `type` parameter."""

    PLANET = 1
    DEBRIS = 2
    MOON = 3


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
    10. `cargo` is what to load (food is sent only when not None).
    """

    ships: Mapping[TechId, int]
    target: Coords
    mission: Mission
    speed: int = SPEED_MAX_PERCENT
    cargo: Resources = field(default_factory=Resources)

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


@dataclass(frozen=True)
class TargetCheck:
    """Answer of fleetdispatch `checkTarget` for a target and a set of ships."""

    inhabited: bool
    player_name: str | None
    is_strong: bool
    is_outlaw: bool
    missions: tuple[Mission, ...]
    raw: Mapping[str, Any] = field(default_factory=dict)


# --------------------------------------------------------------------------- interfaces


@runtime_checkable
class GameClient(Protocol):
    """Authenticated access to the game's HTTP endpoints from inside the logged-in page.

    URL shape: `index.php?page=<page_name>&component=<component>&action=<action>&<query>`.

    Planet selection: `planet_id` is the game's planet id. When not None the client adds
    `cp=<planet_id>` to the URL; None means the planet the session currently has selected.
    Callers never put `cp` or `planetId` in `params`/`form` themselves.

    Serialization: the token rotates on every token-bearing response, so one call is one
    locked request/response (the implementation holds `SessionManager.lock` per call).
    Multi-step flows that must not interleave (check then send) are the caller's concern.
    """

    async def get_json(
        self,
        page_name: str,
        component: str,
        action: str,
        params: QueryParams | None = None,
        *,
        planet_id: int | None = None,
    ) -> dict[str, Any]:
        """GET an endpoint and return the decoded JSON.

        `params` are extra query parameters, including fixed flags such as `asJson=1` or
        `ajax=1`. A `newAjaxToken` in the response replaces the stored token. Failures are
        raised like `post_action`.
        """
        ...

    async def get_html(
        self,
        component: str,
        params: QueryParams | None = None,
        *,
        planet_id: int | None = None,
    ) -> str:
        """GET `page=ingame&component=<component>` and return the page HTML (list markup)."""
        ...

    async def post_action(
        self,
        page_name: str,
        component: str,
        action: str,
        form: QueryParams,
        *,
        query: QueryParams | None = None,
        planet_id: int | None = None,
    ) -> dict[str, Any]:
        """POST a form to an action endpoint and return the decoded JSON.

        The client injects the `token` field into `form` and, after the response, stores
        `newAjaxToken`. `query` holds the fixed URL flags (e.g. `asJson=1`). Raises
        `GameActionError` when the game reports a failure (`success` false, `status` other than
        "success", or non-empty `errors`; the message is `errors[0].message`) and `TokenError`
        when no valid token is available.
        """
        ...


@runtime_checkable
class Catalog(Protocol):
    """Lookup of the technology catalog (loaded from the bundled data file)."""

    def resolve(self, ref: str | int) -> Tech:
        """Return the Tech for an id, css key, or English/Spanish display name or alias.

        Strings match case- and accent-insensitively; numeric strings count as ids.
        Raises `UnknownTechError` (with close matches in the message) when nothing matches.
        """
        ...

    def by_category(self, category: TechCategory) -> list[Tech]:
        """All techs of a category, in catalog order."""
        ...

    def all(self) -> list[Tech]:
        """Every tech in the catalog."""
        ...

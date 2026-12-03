"""Contract of the game action layer, re-exported from its three parts.

`models` (values and validation), `errors`, `protocols` (injected interfaces). Modules import from
here, never from a sibling implementation, so the catalog, client, state, actions and fleet
modules can be built and tested independently.
"""

from ogame_bot.game.errors import GameActionError, GameError, TokenError, UnknownTechError
from ogame_bot.game.models import (
    ActionResult,
    Coords,
    CoordsKind,
    Cost,
    EventCounts,
    EventSnapshot,
    FleetEvent,
    FleetOrder,
    FleetStatus,
    Mission,
    QueryParams,
    QueueEntry,
    Queues,
    Resources,
    TargetCheck,
    Tech,
    TechCategory,
    TechDetails,
    TechId,
    TechState,
    TechStatus,
    UniverseLimits,
)
from ogame_bot.game.protocols import Catalog, GameClient, TechDetailsReader

__all__ = [
    "ActionResult",
    "Catalog",
    "Coords",
    "CoordsKind",
    "Cost",
    "EventCounts",
    "EventSnapshot",
    "FleetEvent",
    "FleetOrder",
    "FleetStatus",
    "GameActionError",
    "GameClient",
    "GameError",
    "Mission",
    "QueryParams",
    "QueueEntry",
    "Queues",
    "Resources",
    "TargetCheck",
    "Tech",
    "TechCategory",
    "TechDetails",
    "TechDetailsReader",
    "TechId",
    "TechState",
    "TechStatus",
    "TokenError",
    "UniverseLimits",
    "UnknownTechError",
]

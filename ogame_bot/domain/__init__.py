"""OOP facade over the game and the planner: Account, Planet and item objects.

Domain objects hold observed state and talk to the game only through a `GamePort`. The planner
(pure) decides what to do; `AccountRunner` executes it through the items.
"""

from ogame_bot.domain.account import Account
from ogame_bot.domain.factory import AccountWiring, build_account, load_account
from ogame_bot.domain.income import NullIncome
from ogame_bot.domain.items import (
    Building,
    DefenseType,
    Item,
    LeveledItem,
    Research,
    ShipType,
    UnitItem,
)
from ogame_bot.domain.live_port import LiveGamePort
from ogame_bot.domain.manifest import AccountManifest, PlanetEntry, load_manifest, parse_manifest
from ogame_bot.domain.path_runner import (
    AccountRunner,
    ExecutedOrder,
    ProgressRecorder,
    TickResult,
    TickStrategy,
)
from ogame_bot.domain.planet import Planet, PlanetSpot
from ogame_bot.domain.ports import GamePort, ItemContext, LevelsProvider
from ogame_bot.domain.progress_store import JsonProgressRecorder
from ogame_bot.domain.standing import CargoStandingOrder

__all__ = [
    "Account",
    "AccountManifest",
    "AccountRunner",
    "AccountWiring",
    "Building",
    "DefenseType",
    "ExecutedOrder",
    "GamePort",
    "Item",
    "ItemContext",
    "LeveledItem",
    "LevelsProvider",
    "LiveGamePort",
    "Planet",
    "PlanetEntry",
    "PlanetSpot",
    "ProgressRecorder",
    "Research",
    "ShipType",
    "TickResult",
    "TickStrategy",
    "UnitItem",
    "CargoStandingOrder",
    "JsonProgressRecorder",
    "NullIncome",
    "build_account",
    "load_account",
    "load_manifest",
    "parse_manifest",
]

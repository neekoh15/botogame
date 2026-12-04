"""Single source of the game's endpoints, fixed URL flags and form field names.

Values come from the live map of the game (`.all-aboard/research/game-api-map.md`). Client,
actions, state and fleet all read them from here; none of them spells a URL or field name itself.
"""

from collections.abc import Mapping
from dataclasses import dataclass

from ogame_bot.game.contracts import TechCategory, TechId

PAGE_INGAME = "ingame"
PAGE_COMPONENT_ONLY = "componentOnly"

PLANET_SELECTOR_PARAM = "cp"
"""URL parameter that selects the planet; set by the client from `planet_id`."""
TOKEN_FIELD = "token"
NEW_TOKEN_FIELD = "newAjaxToken"


@dataclass(frozen=True)
class Endpoint:
    """One game endpoint: the arguments `GameClient` methods take, plus its fixed URL flags.

    `flags` are the constant query parameters (`asJson=1` or `ajax=1`); pass
    `endpoint.query(extra...)` as `params` for GET and as `query` for POST.
    """

    page: str
    component: str
    action: str | None = None
    flags: tuple[tuple[str, str], ...] = ()

    def query(self, **extra: str | int) -> Mapping[str, str | int]:
        """Fixed flags plus per-call extras (e.g. `technology=204`)."""
        return {**dict(self.flags), **extra}


_AS_JSON = (("asJson", "1"),)
_AJAX = (("ajax", "1"),)

# --- reads
FETCH_RESOURCES = Endpoint(PAGE_COMPONENT_ONLY, "resourcesbar", "fetchResources", _AS_JSON)
"""GET. JSON `resources.{metal,crystal,deuterium,energy,darkmatter,food,population}.amount`."""
FETCH_EVENT_BOX = Endpoint(PAGE_INGAME, "eventlist", "fetchEventBox", _AS_JSON)
"""GET. JSON with `hostile`, `neutral`, `friendly` counts."""
CATCH_EVENTS = Endpoint(PAGE_INGAME, "eventlist", "catchEvents", _AJAX)
"""GET. JSON `content.eventlist` HTML with the fleet movements."""
TECH_DETAILS = Endpoint(PAGE_INGAME, "technologydetails", "getDetails", _AJAX)
"""GET with extra `technology=<id>`. JSON `content.technologydetails` HTML (costs, max)."""
FETCH_SOLAR_SYSTEM = Endpoint(PAGE_INGAME, "galaxy", "fetchSolarSystemData", _AS_JSON)
"""POST with form `galaxy`, `system`. Read-only."""

GET_MESSAGES_LIST = Endpoint(PAGE_COMPONENT_ONLY, "messages", "getMessagesList", _AS_JSON)
"""POST. Form `activeSubTab`, `showTrash`, `messagePage`; the list markup comes back inside the
reply. Read-only (never flag or delete messages). Reply shape NOT EXERCISED live."""

# --- build / research / demolish / cancel (all categories share these)
SCHEDULE_ENTRY = Endpoint(PAGE_COMPONENT_ONLY, "buildlistactions", "scheduleEntry", _AS_JSON)
"""POST. Form `technologyId`, `amount`, `mode`. Planet: pass `planet_id` to the client."""
CANCEL_ENTRY = Endpoint(PAGE_COMPONENT_ONLY, "buildlistactions", "cancelEntry", _AS_JSON)
"""POST. Form `technologyId`, `listId`."""

# --- fleet
CHECK_TARGET = Endpoint(PAGE_INGAME, "fleetdispatch", "checkTarget", _AS_JSON)
SEND_FLEET = Endpoint(PAGE_INGAME, "fleetdispatch", "sendFleet", _AS_JSON)
RECALL_FLEET = Endpoint(PAGE_INGAME, "movement", "recallFleet", _AS_JSON)

# --- form values
MODE_BUILD = 1
"""`mode` of scheduleEntry: build, upgrade, research, or queue ships/defense."""
MODE_DEMOLISH = 3
DEFAULT_AMOUNT = 1

FIELD_TECHNOLOGY_ID = "technologyId"
FIELD_AMOUNT = "amount"
FIELD_MODE = "mode"
FIELD_LIST_ID = "listId"
FIELD_FLEET_ID = "fleetId"
FIELD_ACTIVE_SUB_TAB = "activeSubTab"
FIELD_SHOW_TRASH = "showTrash"
FIELD_MESSAGE_PAGE = "messagePage"
SUB_TAB_EXPEDITIONS = 22
"""`activeSubTab` of the messages list that holds the expedition reports."""
FIELD_TECHNOLOGY = "technology"

# Fleet form fields (checkTarget and sendFleet).
FIELD_GALAXY = "galaxy"
FIELD_SYSTEM = "system"
FIELD_POSITION = "position"
FIELD_TARGET_TYPE = "type"
FIELD_UNION = "union"
FIELD_HOLDING_TIME = "holdingtime"
FIELD_RETREAT_AFTER_DEFENDER_RETREAT = "retreatAfterDefenderRetreat"
FIELD_LOOT_FOOD_ON_ATTACK = "lootFoodOnAttack"
FIELD_FORCE = "force"
FIELD_PRIO_METAL = "prioMetal"
FIELD_PRIO_CRYSTAL = "prioCrystal"
FIELD_PRIO_DEUTERIUM = "prioDeuterium"
FIELD_PRIO_FOOD = "prioFood"
FIELD_MISSION = "mission"
FIELD_SPEED = "speed"
FIELD_METAL = "metal"
FIELD_CRYSTAL = "crystal"
FIELD_DEUTERIUM = "deuterium"
FIELD_FOOD = "food"
SHIP_FIELD_PREFIX = "am"
FIELD_COLONY_SHIP = "cs"
FIELD_RECYCLER = "recycler"
"""checkTarget flags (0/1): the fleet holds a colony ship / a recycler."""

# Default loading priorities the game's own form sends (1 = loaded first).
PRIO_METAL = 2
PRIO_CRYSTAL = 3
PRIO_DEUTERIUM = 4
PRIO_FOOD = 1
FLAG_OFF = 0
FLAG_ON = 1
"""Values of the 0/1 form flags (`retreatAfterDefenderRetreat`, `lootFoodOnAttack`, `force`)."""


def ship_field(ship_id: TechId) -> str:
    """Form field carrying the count of one ship type (`am<shipId>`)."""
    return f"{SHIP_FIELD_PREFIX}{ship_id}"


# --- page reads (GET page=ingame&component=<name>)
COMPONENT_OVERVIEW = "overview"
"""Overview page: holds the building, research and shipyard production boxes."""
COMPONENT_FLEETDISPATCH = "fleetdispatch"
"""Fleet dispatch page: JS vars with the fleet slots and the ships on the planet."""
COMPONENT_MOVEMENT = "movement"
"""Fleet movement page: one block per own fleet in flight, with its ships."""

# --- tech list pages (GET page=ingame&component=<name>)
CATEGORY_COMPONENTS: Mapping[TechCategory, tuple[str, ...]] = {
    TechCategory.BUILDING: ("supplies", "facilities"),
    TechCategory.RESEARCH: ("research",),
    TechCategory.SHIP: ("shipyard",),
    TechCategory.DEFENSE: ("defenses",),
    TechCategory.LF_BUILDING: ("lfbuildings",),
    TechCategory.LF_RESEARCH: ("lfresearch",),
}
"""Game components whose HTML lists a category (`GameClient.get_html`)."""

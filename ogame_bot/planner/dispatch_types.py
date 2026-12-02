"""Types of the dispatch decision: the world it reads and the heads it leaves blocked."""

from collections.abc import Mapping
from dataclasses import dataclass, field

from ogame_bot.planner.paths import StepRef
from ogame_bot.planner.specs import ItemKey, PlayerClass
from ogame_bot.planner.states import DEFAULT_HEAD_ORDER, Amounts, QueueKind
from ogame_bot.planner.timeline import WaitReason


@dataclass(frozen=True)
class PlanetView:
    """What dispatch needs of one planet: its building and unit levels (not account research),
    its stock now, which of its queues (BUILDING, SHIPYARD) are busy, and `building_item`, the
    item the BUILDING queue is running or just started (None when idle or unknown). Dispatch
    reads it to refuse a shipyard job while a shipyard or nanite upgrade runs on the planet."""

    levels: Mapping[ItemKey, int] = field(default_factory=dict)
    stock: Amounts = field(default_factory=Amounts)
    busy: frozenset[QueueKind] = frozenset()
    building_item: ItemKey | None = None


@dataclass(frozen=True)
class WorldView:
    """The world dispatch decides on. `research_levels` are the account's research levels;
    `planets` are keyed by planet id; `research_busy` says the single research queue is running;
    research is paid from the stock of `research_planet_id`."""

    research_levels: Mapping[ItemKey, int]
    planets: Mapping[int, PlanetView]
    research_busy: bool
    research_planet_id: int
    player_class: PlayerClass
    head_order: tuple[QueueKind, ...] = DEFAULT_HEAD_ORDER


@dataclass(frozen=True)
class BlockedHead:
    """A queue head that did not start and why. `cost` is what it would cost (the whole batch
    for a shipyard step, one unit's cost when nothing is affordable), None when it cannot be
    priced (e.g. unknown item)."""

    ref: StepRef
    planet_id: int
    wait: WaitReason
    cost: Amounts | None = None

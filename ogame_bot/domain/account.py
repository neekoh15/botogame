"""The account: player class, shared research, the research path and the planets."""

from ogame_bot.domain.items import Research
from ogame_bot.domain.planet import Planet
from ogame_bot.domain.ports import ItemContext
from ogame_bot.planner.contracts import (
    GameRules,
    ItemKey,
    Path,
    PathSet,
    PathSetProgress,
    PlayerClass,
    QueueKind,
    Snapshot,
)


class Account:
    """Root of the domain. Research is shared by all planets: it has its own path and is
    executed from `research_planet_id` (its port pays and runs the job).

    Levels change only in `refresh()`.
    """

    def __init__(
        self,
        player_class: PlayerClass,
        rules: GameRules,
        research_planet_id: int,
        head_order: tuple[QueueKind, ...],
    ) -> None:
        self.player_class = player_class
        self.rules = rules
        self.research_planet_id = research_planet_id
        self.head_order = head_order
        self.research: dict[ItemKey, Research] = {}
        self.research_path: Path | None = None
        self.research_progress = PathSetProgress()
        self.planets: dict[int, Planet] = {}

    def add_planet(self, planet: Planet) -> None:
        """Register `planet` under its id; ValueError if the id is already taken."""
        raise NotImplementedError

    def research_context(self) -> ItemContext:
        """Context for research items: account levels, port of the research planet."""
        raise NotImplementedError

    async def refresh(self) -> None:
        """Refresh research levels and every planet."""
        raise NotImplementedError

    def snapshot(self, taken_at: float) -> Snapshot:
        """The planner snapshot of the last `refresh()`, stamped `taken_at` (epoch seconds)."""
        raise NotImplementedError

    def path_set(self) -> PathSet:
        """The research path plus each planet's path."""
        raise NotImplementedError

    def research_busy(self) -> bool:
        """True if a research job is running (needs the queue reader; see `GamePort.queues`)."""
        raise NotImplementedError

    def planet(self, planet_id: int) -> Planet:
        """The planet with that id; KeyError if unknown."""
        raise NotImplementedError

    async def advance(self, now: float) -> None:
        """One tick: refresh, then run the next jobs of the paths (see `AccountRunner`)."""
        raise NotImplementedError

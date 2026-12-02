"""The account: player class, shared research, the research path and the planets."""

from typing import Any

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
    StepRef,
)


class Account:
    """Root of the domain. Research is shared by all planets: it has its own path and is
    executed from `research_planet_id` (its port pays and runs the job).

    Levels change only in `refresh()`. This class is the single owner of the in-memory path
    progress; `AccountRunner` is the only executor of jobs.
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
        """Context for research items: port of the research planet; levels are
        `levels_of(AccountState, research planet's PlanetState)`."""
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

    def progress(self) -> PathSetProgress:
        """Research progress and every planet's progress merged into one."""
        raise NotImplementedError

    def world_view(self) -> Any:
        """The `WorldView` (planner.dispatch: levels, stock and busy queues per planet,
        `research_busy`, `research_planet_id`, `head_order`) of the last `refresh()`.

        TODO: annotate as `WorldView` once planner.dispatch is on develop (feat/planner-skeleton).
        """
        raise NotImplementedError

    def research_busy(self) -> bool:
        """True if the research queue runs a job: reads the research planet's cached queues
        (`Planet.busy`); synchronous."""
        raise NotImplementedError

    def planet(self, planet_id: int) -> Planet:
        """The planet with that id; KeyError if unknown."""
        raise NotImplementedError

    def mark_done(self, ref: StepRef) -> None:
        """Record in memory that the step `ref` is finished (research or planet progress)."""
        raise NotImplementedError

    def add_units(self, ref: StepRef, n: int) -> None:
        """Add `n` built units to the in-memory count of the shipyard step `ref`."""
        raise NotImplementedError

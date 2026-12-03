"""The account: player class, shared research, the research path and the planets."""

import logging
import time
from dataclasses import replace

from ogame_bot.domain.items import Research, record_states
from ogame_bot.domain.planet import Planet
from ogame_bot.domain.ports import ItemContext
from ogame_bot.game.contracts import TechCategory
from ogame_bot.planner.auto.contracts import AutoConfig, AutoInputs, AutoPlan, AutoPlanner
from ogame_bot.planner.contracts import (
    AccountState,
    GameRules,
    ItemKey,
    Path,
    PathSet,
    PathSetProgress,
    PlayerClass,
    QueuedJob,
    QueueKind,
    Snapshot,
    StepRef,
    levels_of,
)
from ogame_bot.planner.dispatch import PlanetView, WorldView
from ogame_bot.planner.paths import PLANET_SCOPE_PREFIX, RESEARCH_SCOPE
from ogame_bot.planner.progress import derive_progress

logger = logging.getLogger(__name__)

_PLANET_QUEUES = (QueueKind.BUILDING, QueueKind.SHIPYARD)
"""The queues a planet owns; research is the account's."""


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
        self.auto_planner: AutoPlanner | None = None
        """Inserts auto steps into the paths on each `refresh()`; None turns the rules off."""
        self.auto_config = AutoConfig()
        self._auto_plan: AutoPlan | None = None

    def add_planet(self, planet: Planet) -> None:
        """Register `planet` under its id; ValueError if the id is already taken."""
        if planet.id in self.planets:
            raise ValueError(f"planet {planet.id} is already registered")
        self.planets[planet.id] = planet

    def account_state(self) -> AccountState:
        """Player class and research levels as of the last `refresh()`."""
        return AccountState(self.player_class, {k: r.level for k, r in self.research.items()})

    def research_context(self) -> ItemContext:
        """Context for research items: port of the research planet; levels are
        `levels_of(AccountState, research planet's PlanetState)`."""
        lab_planet = self.planet(self.research_planet_id)

        def levels() -> dict[ItemKey, int]:
            return levels_of(self.account_state(), lab_planet.state())

        return ItemContext(self.rules, levels, lab_planet.port, self.player_class)

    async def refresh(self) -> None:
        """Refresh the queues, then research levels and every planet's levels.

        Queues are always read before the levels they explain (see `Planet.refresh`); the
        research queue is the research planet's, so it is read before the research levels.
        """
        self._auto_plan = None
        lab_planet = self.planet(self.research_planet_id)
        await lab_planet.refresh_queues()
        states = await lab_planet.port.tech_states(TechCategory.RESEARCH)
        record_states(self.research, states, self.research_context(), Research)
        await lab_planet.refresh_levels()
        for planet in self.planets.values():
            if planet is not lab_planet:
                await planet.refresh()
        self._auto_plan = self._plan_auto()

    def snapshot(self, taken_at: float) -> Snapshot:
        """The planner snapshot of the last `refresh()`, stamped `taken_at` (epoch seconds)."""
        return Snapshot(
            taken_at=taken_at,
            account=self.account_state(),
            planets=tuple(p.state() for p in self.planets.values()),
            research_planet_id=self.research_planet_id,
            queued=self.queued_jobs(),
        )

    def base_path_set(self) -> PathSet:
        """The research path plus each planet's path as the TOML files give them (planets
        without a path are left out); ValueError when the research path is not set."""
        if self.research_path is None:
            raise ValueError("the account has no research path")
        paths = {pid: p.path for pid, p in self.planets.items() if p.path is not None}
        return PathSet(self.research_path, paths)

    def auto_plan(self) -> AutoPlan | None:
        """The auto plan worked out by the last `refresh()`; None when there is no planner or
        it failed."""
        return self._auto_plan

    def path_set(self) -> PathSet:
        """The paths to run this tick: the base paths with the auto steps inserted, or the
        base paths when there is no auto plan."""
        if self._auto_plan is None:
            return self.base_path_set()
        return self._auto_plan.paths

    def progress(self) -> PathSetProgress:
        """Progress of every path: what the world shows (snapshot of the last `refresh()`, taken
        now) merged with the in-memory research and planet progress. Only the base paths
        count: auto steps are never part of the done prefix."""
        return derive_progress(self.base_path_set(), self.snapshot(time.time()), self._recorded())

    def world_view(self) -> WorldView:
        """The `WorldView` (levels, stock and busy queues per planet, `research_busy`,
        `research_planet_id`, `head_order`) of the last `refresh()`."""
        planets = {pid: self._planet_view(p) for pid, p in self.planets.items()}
        return WorldView(
            research_levels={k: r.level for k, r in self.research.items()},
            planets=planets,
            research_busy=self.research_busy(),
            research_planet_id=self.research_planet_id,
            player_class=self.player_class,
            head_order=self.head_order,
        )

    def research_busy(self) -> bool:
        """True if the research queue runs a job: reads the research planet's cached queues
        (`Planet.busy`); synchronous."""
        return self.planet(self.research_planet_id).busy(QueueKind.RESEARCH)

    def planet(self, planet_id: int) -> Planet:
        """The planet with that id; KeyError if unknown."""
        try:
            return self.planets[planet_id]
        except KeyError:
            raise KeyError(f"unknown planet id: {planet_id}") from None

    def mark_done(self, ref: StepRef) -> None:
        """Record in memory that the step `ref` is finished (research or planet progress)."""
        progress = self._progress_of(ref)
        self._set_progress(ref, replace(progress, done=progress.done | {ref}))

    def add_units(self, ref: StepRef, n: int) -> None:
        """Add `n` built units to the in-memory count of the shipyard step `ref`."""
        progress = self._progress_of(ref)
        built = {**progress.units_built, ref: progress.units_built.get(ref, 0) + n}
        self._set_progress(ref, replace(progress, units_built=built))

    def _recorded(self) -> PathSetProgress:
        parts = [self.research_progress, *(p.progress for p in self.planets.values())]
        return PathSetProgress(
            done=frozenset().union(*(p.done for p in parts)),
            units_built={ref: n for p in parts for ref, n in p.units_built.items()},
        )

    def _progress_of(self, ref: StepRef) -> PathSetProgress:
        if ref.path_id == RESEARCH_SCOPE:
            return self.research_progress
        return self.planet(_planet_id_of(ref)).progress

    def _set_progress(self, ref: StepRef, progress: PathSetProgress) -> None:
        if ref.path_id == RESEARCH_SCOPE:
            self.research_progress = progress
        else:
            self.planet(_planet_id_of(ref)).progress = progress

    def _plan_auto(self) -> AutoPlan | None:
        """Run the auto planner on the refreshed world; None (the TOML paths) when there is no
        planner or it raises."""
        if self.auto_planner is None:
            return None
        try:
            paths = self.base_path_set()
            economies = {pid: e for pid, p in self.planets.items() if (e := p.economy())}
            inputs = AutoInputs(
                rules=self.auto_config,
                paths=paths,
                progress=derive_progress(paths, self.snapshot(time.time()), self._recorded()),
                view=self.world_view(),
                queued=self.queued_jobs(),
                economies=economies,
            )
            return self.auto_planner.plan(inputs)
        except Exception as exc:  # the auto rules must not stop the TOML paths
            logger.warning(
                "auto planner failed, using the TOML paths: %s: %s",
                type(exc).__name__,
                exc,
                exc_info=logger.isEnabledFor(logging.DEBUG),
            )
            return None

    def _planet_view(self, planet: Planet) -> PlanetView:
        state = planet.state()
        return PlanetView(
            levels={**state.buildings, **state.units},
            stock=state.stock,
            busy=frozenset(q for q in _PLANET_QUEUES if planet.busy(q)),
            building_item=planet.building_item(),
        )

    def queued_jobs(self) -> tuple[QueuedJob, ...]:
        """Every planet's own jobs plus the research jobs of the research planet only."""
        jobs: list[QueuedJob] = []
        for pid, planet in self.planets.items():
            for job in planet.queued_jobs():
                if job.queue is not QueueKind.RESEARCH or pid == self.research_planet_id:
                    jobs.append(job)
        return tuple(jobs)


def _planet_id_of(ref: StepRef) -> int:
    if not ref.path_id.startswith(PLANET_SCOPE_PREFIX):
        raise ValueError(f"not a planet path: {ref.path_id!r}")
    return int(ref.path_id.removeprefix(PLANET_SCOPE_PREFIX))

"""Finding the queue heads: the first unfinished step of every (path, queue)."""

from collections.abc import Iterator
from dataclasses import dataclass

from ogame_bot.planner.dispatch_types import WorldView
from ogame_bot.planner.paths import Path, PathSet, PathSetProgress, PathStep, StepRef
from ogame_bot.planner.specs import ItemKey
from ogame_bot.planner.states import QueueKind

_PLANET_QUEUES = (QueueKind.BUILDING, QueueKind.SHIPYARD)


@dataclass(frozen=True)
class Head:
    """The step a queue is waiting on. `planet_id` is the planet that runs and pays it (the
    research planet for a research step); `units_built` is what a shipyard step already has."""

    ref: StepRef
    index: int
    step: PathStep
    planet_id: int
    units_built: int = 0


def levels_for(view: WorldView, planet_id: int) -> dict[ItemKey, int]:
    """Levels a job paid by `planet_id` sees: account research plus that planet's levels."""
    return {**view.research_levels, **view.planets[planet_id].levels}


def find_heads(paths: PathSet, progress: PathSetProgress, view: WorldView) -> list[Head]:
    """Every queue head, in dispatch order: `view.head_order`, then planet id.

    Paths of planets missing from the view have no heads.
    """
    heads = list(_research_heads(paths.research, progress, view))
    for planet_id in sorted(paths.planets):
        if planet_id in view.planets:
            heads.extend(_planet_heads(paths.planets[planet_id], planet_id, progress, view))
    rank = {queue: i for i, queue in enumerate(view.head_order)}
    return sorted(heads, key=lambda h: (rank.get(h.step.queue, len(rank)), h.planet_id))


def _research_heads(path: Path, progress: PathSetProgress, view: WorldView) -> Iterator[Head]:
    planet_id = view.research_planet_id
    if planet_id not in view.planets:
        return
    head = _first_unfinished(path, QueueKind.RESEARCH, planet_id, progress, view)
    if head is not None:
        yield head


def _planet_heads(
    path: Path, planet_id: int, progress: PathSetProgress, view: WorldView
) -> Iterator[Head]:
    for queue in _PLANET_QUEUES:
        head = _first_unfinished(path, queue, planet_id, progress, view)
        if head is not None:
            yield head


def _first_unfinished(
    path: Path, queue: QueueKind, planet_id: int, progress: PathSetProgress, view: WorldView
) -> Head | None:
    levels = levels_for(view, planet_id)
    for index, step in enumerate(path.steps):
        if step.queue is not queue:
            continue
        ref = StepRef(path.scope, step.id)
        built = progress.units_built.get(ref, 0)
        if not _finished(ref, step, built, progress, levels):
            return Head(ref, index, step, planet_id, built)
    return None


def _finished(
    ref: StepRef, step: PathStep, built: int, progress: PathSetProgress, levels: dict[ItemKey, int]
) -> bool:
    """Done per progress, or already at the target (defensive: progress should say so)."""
    if ref in progress.done:
        return True
    if step.queue is QueueKind.SHIPYARD:
        return built >= step.target
    return levels.get(step.item, 0) >= step.target

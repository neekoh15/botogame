"""Derives how far the paths are from the observed snapshot and the runner's own records."""

from ogame_bot.planner.paths import Path, PathSet, PathSetProgress, PathStep, StepRef
from ogame_bot.planner.states import QueueKind, Snapshot


def derive_progress(
    paths: PathSet, snapshot: Snapshot, recorded: PathSetProgress
) -> PathSetProgress:
    """`PathSetProgress` of `paths` given the world and what was `recorded`.

    A building/research step is done when the snapshot level of its item (account research, or
    the planet's building level) is >= its target. A shipyard step is done when the planet's
    unit count is >= its target, or `recorded.units_built` reaches it; `units_built` is the larger
    of the recorded count and the unit count in the snapshot, capped at the target.
    Steps are evaluated in order per (path, queue): a step is done only if every earlier step of
    the same path and queue is done, so progress is a prefix of each queue of each path (a
    planet path mixes BUILDING and SHIPYARD steps that run in parallel).
    `recorded.done` is honoured only inside that prefix; snapshot
    levels win over it. A shipyard step done through `recorded.done` reports its target as
    `units_built`. A planet path whose planet is not in the snapshot is skipped (no progress).
    """
    done: set[StepRef] = set()
    units_built: dict[StepRef, int] = {}
    known = {planet.planet_id for planet in snapshot.planets}
    for path in [paths.research, *paths.planets.values()]:
        if path.planet_id is not None and path.planet_id not in known:
            continue
        for queue in QueueKind:
            _derive_queue(path, queue, snapshot, recorded, done, units_built)
    return PathSetProgress(done=frozenset(done), units_built=units_built)


def _derive_queue(
    path: Path,
    queue: QueueKind,
    snapshot: Snapshot,
    recorded: PathSetProgress,
    done: set[StepRef],
    units_built: dict[StepRef, int],
) -> None:
    """Walk the steps of one (path, queue) in order, stopping at the first unfinished one."""
    for step in path.steps:
        if step.queue != queue:
            continue
        ref = StepRef(path.scope, step.id)
        built = _units_built(path, step, ref, snapshot, recorded)
        if built is not None:
            units_built[ref] = built
        reached = _level_of(path, step, snapshot) if built is None else built
        if reached < step.target and ref not in recorded.done:
            return
        if built is not None:
            units_built[ref] = step.target
        done.add(ref)


def _units_built(
    path: Path, step: PathStep, ref: StepRef, snapshot: Snapshot, recorded: PathSetProgress
) -> int | None:
    """Units counted for a shipyard step (None for other queues), capped at the target."""
    if step.queue != QueueKind.SHIPYARD or path.planet_id is None:
        return None
    in_snapshot = snapshot.planet(path.planet_id).units.get(step.item, 0)
    return min(step.target, max(recorded.units_built.get(ref, 0), in_snapshot))


def _level_of(path: Path, step: PathStep, snapshot: Snapshot) -> int:
    if step.queue == QueueKind.RESEARCH:
        return snapshot.account.research.get(step.item, 0)
    if path.planet_id is None:
        return 0
    return snapshot.planet(path.planet_id).buildings.get(step.item, 0)

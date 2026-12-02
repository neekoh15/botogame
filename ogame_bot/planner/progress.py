"""Derives how far the paths are from the observed snapshot and the runner's own records."""

from ogame_bot.planner.paths import PathSet, PathSetProgress
from ogame_bot.planner.states import Snapshot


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
    levels win over it.
    """
    raise NotImplementedError

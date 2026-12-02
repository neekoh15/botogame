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
    of the recorded count and the unit count in the snapshot, capped at the target. Steps that
    `recorded.done` lists stay done. Steps are evaluated in path order: a step is done only if
    every earlier step of its path is done, so progress is always a prefix of each path.
    """
    raise NotImplementedError

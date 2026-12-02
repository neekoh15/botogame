"""Checks that look across paths and against the snapshot, without simulating."""

from ogame_bot.planner.paths import PathSet
from ogame_bot.planner.specs import GameRules
from ogame_bot.planner.states import Snapshot
from ogame_bot.planner.timeline import PathIssue


def cross_issues(rules: GameRules, paths: PathSet, snapshot: Snapshot) -> tuple[PathIssue, ...]:
    """Problems that need the whole set or the snapshot.

    BAD_REFERENCE: an `after` ref to a path or step that does not exist (ERROR).
    DEADLOCK: the graph of `after` refs plus the in-path order has a cycle; `related` lists the
    members (ERROR). REQUIREMENT_NOT_REACHED: a step whose game requirement (see
    `missing_requirements`) is neither met by the snapshot nor reached by an earlier step of
    the right path, counting the research path for planet steps and the lab planet's buildings
    for research steps (ERROR). ALREADY_DONE: the snapshot already satisfies the step target
    (INFO). Steps whose item is unknown are skipped (`path_issues` reports them).
    """
    raise NotImplementedError

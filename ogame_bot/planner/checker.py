"""Checks a path set end to end: static checks plus a projection."""

from ogame_bot.planner.paths import PathSet, PathSetProgress
from ogame_bot.planner.protocols import Projector
from ogame_bot.planner.specs import GameRules
from ogame_bot.planner.states import Snapshot
from ogame_bot.planner.timeline import CheckReport


def check_paths(
    rules: GameRules,
    paths: PathSet,
    snapshot: Snapshot,
    projector: Projector,
    *,
    recorded: PathSetProgress | None = None,
) -> CheckReport:
    """Report for `paths`: `path_issues` of every path, `cross_issues`, and a timeline.

    The timeline is projected only when there is no ERROR among the static issues (a broken path
    set would give a meaningless projection); otherwise `CheckReport.timeline` is None. Progress
    comes from `derive_progress` with `recorded` (empty when None), so unit progress counts.
    Each entry of `Timeline.unscheduled` becomes an INFEASIBLE ERROR issue on its step.
    Issues keep path order, research path first.
    """
    raise NotImplementedError

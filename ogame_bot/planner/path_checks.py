"""Checks that look at one path alone, without simulating."""

from ogame_bot.planner.paths import Path
from ogame_bot.planner.specs import GameRules
from ogame_bot.planner.timeline import PathIssue


def path_issues(rules: GameRules, path: Path) -> tuple[PathIssue, ...]:
    """Static problems of `path`, in step order.

    Reports (IssueKind): UNKNOWN_ITEM (item not in rules), WRONG_QUEUE (step queue differs from
    `queue_of(spec.category)`), WRONG_PATH_KIND (research item outside the research path, or a
    building/unit inside it), BAD_DEPENDENCY (an `after` ref in the same path to the same or a
    later step), BAD_REFERENCE is left to `cross_issues`, NON_MONOTONIC (a target below an
    earlier target of the same item; building/research only). All are ERROR severity. Duplicate
    step ids cannot reach here: `Path` rejects them.
    """
    raise NotImplementedError

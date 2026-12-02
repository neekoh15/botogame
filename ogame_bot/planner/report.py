"""Renders timelines and check reports as markdown for the user to review."""

from ogame_bot.planner.timeline import CheckReport, Timeline


def render_timeline(timeline: Timeline) -> str:
    """Markdown table of the jobs in start order: wall-clock start/end (from
    `Timeline.taken_at` plus the offsets), path, step, item, level or amount, cost, duration and
    wait reason; then the unscheduled steps and the makespan."""
    raise NotImplementedError


def render_check(report: CheckReport) -> str:
    """Markdown of a check: an ok/not-ok verdict, the issues grouped by severity (ERROR
    first, each with its step ref and message), then `render_timeline` when there is a
    timeline."""
    raise NotImplementedError

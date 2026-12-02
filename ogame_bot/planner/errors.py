"""Errors of the planner. Specific types so callers can tell a bad path from a bad data file."""


class PlannerError(Exception):
    """Base of every planner error."""


class UnknownItemError(PlannerError):
    """An item key is not in the game rules."""


class RequirementCycleError(PlannerError):
    """The item requirements form a cycle, so no order of building can satisfy them."""


class PathError(PlannerError):
    """A path or step reference is malformed (bad ref text, duplicate step id, unknown path)."""


class DataFileError(PlannerError):
    """A data file (formulas, path, snapshot, progress) cannot be read or has the wrong shape."""

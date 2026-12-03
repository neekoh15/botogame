"""Defined paths: ordered steps the bot follows strictly, one research path and one per planet."""

import re
from collections.abc import Mapping
from dataclasses import dataclass, field

from ogame_bot.planner.errors import PathError
from ogame_bot.planner.specs import ItemKey
from ogame_bot.planner.states import QueueKind

RESEARCH_SCOPE = "research"
PLANET_SCOPE_PREFIX = "planet-"
AUTO_STEP_PREFIX = "auto."
_REF_SEPARATOR = ":"
_STEP_ID = re.compile(r"[A-Za-z0-9_.\-]+", re.ASCII)
_PLANET_SCOPE = re.compile(rf"{PLANET_SCOPE_PREFIX}(0|[1-9][0-9]*)", re.ASCII)


def _check_scope(scope: str) -> None:
    if scope != RESEARCH_SCOPE and not _PLANET_SCOPE.fullmatch(scope):
        raise PathError(f"bad path scope {scope!r}: use 'research' or 'planet-<id>'")


def auto_step_id(item: ItemKey, target: int) -> str:
    """Id of a step the auto rules add (never written in path files): "auto.<item>.<target>"."""
    return f"{AUTO_STEP_PREFIX}{item}.{target}"


@dataclass(frozen=True)
class StepRef:
    """Address of a step: the path it lives in ("research" / "planet-<id>") and its step id."""

    path_id: str
    step_id: str


def is_auto(ref: StepRef) -> bool:
    """True if the reference points at a step added by the auto rules."""
    return ref.step_id.startswith(AUTO_STEP_PREFIX)


def parse_ref(text: str, home_path_id: str) -> StepRef:
    """Parse a step reference as written in path files.

    A bare id ("b004") points into `home_path_id`; a qualified one ("research:r007",
    "planet-7:b1") names its path. Anything else (empty, extra colons, bad characters, bad
    path scope) raises PathError.
    """
    path_id, sep, step_id = text.rpartition(_REF_SEPARATOR)
    if not sep:
        path_id = home_path_id
    elif _REF_SEPARATOR in path_id:
        raise PathError(f"malformed step reference {text!r}")
    _check_scope(path_id)
    if not _STEP_ID.fullmatch(step_id):
        raise PathError(f"malformed step reference {text!r}")
    return StepRef(path_id, step_id)


@dataclass(frozen=True)
class PathStep:
    """One step: bring `item` to `target` (level, or total units for a shipyard step).

    `queue` is the queue it runs in. `after` lists steps (any path) that must be done first;
    order inside a path is already implied by position, `after` adds cross-path or extra
    dependencies. `phase` and `note` are free text for humans.
    """

    id: str
    item: ItemKey
    queue: QueueKind
    target: int
    after: tuple[StepRef, ...] = ()
    phase: str = ""
    note: str = ""

    def __post_init__(self) -> None:
        if not _STEP_ID.fullmatch(self.id):
            raise PathError(f"bad step id {self.id!r}: use letters, digits, '_', '.', '-'")
        if self.target < 1:
            raise PathError(f"step {self.id}: target must be >= 1, got {self.target}")


@dataclass(frozen=True)
class Path:
    """An ordered list of steps followed strictly. `scope` is "research" or "planet-<id>".

    The research path holds RESEARCH steps; a planet path holds BUILDING and SHIPYARD steps
    (the checker reports violations, the type does not). Step ids are unique per path.
    """

    scope: str
    version: int
    steps: tuple[PathStep, ...] = field(default_factory=tuple)

    def __post_init__(self) -> None:
        _check_scope(self.scope)
        seen: set[str] = set()
        for step in self.steps:
            if step.id in seen:
                raise PathError(f"duplicate step id {step.id!r} in path {self.scope}")
            seen.add(step.id)

    @property
    def kind(self) -> str:
        """ "research" or "planet"."""
        return RESEARCH_SCOPE if self.scope == RESEARCH_SCOPE else "planet"

    @property
    def planet_id(self) -> int | None:
        """The planet id of a planet path; None for the research path."""
        match = _PLANET_SCOPE.fullmatch(self.scope)
        return int(match.group(1)) if match else None


@dataclass(frozen=True)
class PathSet:
    """The account's research path plus the paths of its planets, keyed by planet id."""

    research: Path
    planets: Mapping[int, Path] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.research.kind != RESEARCH_SCOPE:
            raise PathError(f"research path has scope {self.research.scope!r}")
        for planet_id, path in self.planets.items():
            if path.planet_id != planet_id:
                raise PathError(f"planet {planet_id} holds path {path.scope!r}")

    def get(self, path_id: str) -> Path:
        """The path named `path_id`; PathError if it does not exist."""
        if path_id == RESEARCH_SCOPE:
            return self.research
        match = _PLANET_SCOPE.fullmatch(path_id)
        if match and int(match.group(1)) in self.planets:
            return self.planets[int(match.group(1))]
        raise PathError(f"unknown path {path_id!r}")

    def step(self, ref: StepRef) -> PathStep:
        """The step a reference points at; PathError if the path or the step is missing."""
        for step in self.get(ref.path_id).steps:
            if step.id == ref.step_id:
                return step
        raise PathError(f"unknown step {ref.step_id!r} in path {ref.path_id!r}")


@dataclass(frozen=True)
class PathSetProgress:
    """How far the paths are. `done` holds finished steps; `units_built` counts units already
    built for in-progress shipyard steps (a unit step is done when it reaches its target)."""

    done: frozenset[StepRef] = frozenset()
    units_built: Mapping[StepRef, int] = field(default_factory=dict)

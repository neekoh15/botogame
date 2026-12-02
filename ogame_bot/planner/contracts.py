"""Contract of the planner, re-exported from its parts.

`specs` (rules), `states` (observed world), `paths`, `timeline` (outputs), `errors`,
`protocols` (injected interfaces). Modules import from here, never from a sibling
implementation, so formulas, files, simulation and checks can be built independently.
"""

from ogame_bot.planner.errors import (
    DataFileError,
    PathError,
    PlannerError,
    RequirementCycleError,
    UnknownItemError,
)
from ogame_bot.planner.paths import (
    Path,
    PathSet,
    PathSetProgress,
    PathStep,
    StepRef,
    parse_ref,
)
from ogame_bot.planner.protocols import IncomeSource, Projector
from ogame_bot.planner.specs import (
    FormulaConstants,
    GameRules,
    ItemKey,
    ItemSpec,
    PlanetParams,
    PlayerClass,
    ProductionSpec,
    ResourceKind,
    RoundMode,
    StorageSpec,
    UniverseParams,
)
from ogame_bot.planner.states import (
    AccountState,
    Amounts,
    PlanetState,
    QueuedJob,
    QueueKind,
    Snapshot,
    levels_of,
    queue_of,
)
from ogame_bot.planner.timeline import (
    CheckReport,
    IssueKind,
    Job,
    PathIssue,
    ScheduledJob,
    Severity,
    Timeline,
    WaitReason,
)

__all__ = [
    "AccountState",
    "Amounts",
    "CheckReport",
    "DataFileError",
    "FormulaConstants",
    "GameRules",
    "IncomeSource",
    "IssueKind",
    "ItemKey",
    "ItemSpec",
    "Job",
    "Path",
    "PathError",
    "PathIssue",
    "PathSet",
    "PathSetProgress",
    "PathStep",
    "PlanetParams",
    "PlanetState",
    "PlannerError",
    "PlayerClass",
    "ProductionSpec",
    "Projector",
    "QueueKind",
    "QueuedJob",
    "RequirementCycleError",
    "ResourceKind",
    "RoundMode",
    "ScheduledJob",
    "Severity",
    "Snapshot",
    "StepRef",
    "StorageSpec",
    "Timeline",
    "UniverseParams",
    "UnknownItemError",
    "WaitReason",
    "levels_of",
    "parse_ref",
    "queue_of",
]

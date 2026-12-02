"""Interfaces the planner depends on, so income models and projectors can be swapped and faked."""

from typing import Protocol

from ogame_bot.planner.paths import PathSet, PathSetProgress
from ogame_bot.planner.specs import GameRules
from ogame_bot.planner.states import AccountState, Amounts, PlanetState, Snapshot
from ogame_bot.planner.timeline import Timeline


class IncomeSource(Protocol):
    """Resource income of one planet."""

    def rate(self, rules: GameRules, planet: PlanetState, account: AccountState) -> Amounts:
        """Income per SECOND of `planet` at its current levels and the account's research."""
        ...


class Projector(Protocol):
    """Plays a path set forward from a snapshot and returns what would happen."""

    def project(self, paths: PathSet, snapshot: Snapshot, progress: PathSetProgress) -> Timeline:
        """Schedule the unfinished steps of `paths` strictly in path order; pure, no I/O."""
        ...

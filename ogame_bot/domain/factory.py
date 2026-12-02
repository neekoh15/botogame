"""Builds a wired `Account` (planets, items, paths) from a manifest."""

from collections.abc import Callable
from dataclasses import dataclass

from ogame_bot.domain.account import Account
from ogame_bot.domain.manifest import AccountManifest
from ogame_bot.domain.ports import GamePort
from ogame_bot.game.contracts import Catalog
from ogame_bot.planner.contracts import GameRules, PathSet
from ogame_bot.planner.protocols import IncomeSource


@dataclass(frozen=True)
class AccountWiring:
    """The collaborators `build_account` injects: rules, catalog, a port per planet, income."""

    rules: GameRules
    catalog: Catalog
    port_for: Callable[[int], GamePort]
    income: IncomeSource


def build_account(manifest: AccountManifest, paths: PathSet, wiring: AccountWiring) -> Account:
    """Create the account, its planets (each with `wiring.port_for(planet_id)` and
    `wiring.income`) and one item object per catalog tech of the matching category, and
    attach `paths` to the account and planets.
    Items start at level/amount 0; call `Account.refresh()` to read the real ones."""
    raise NotImplementedError

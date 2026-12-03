"""Wires the auto rules an account.toml turns on into the account."""

from ogame_bot.domain.account import Account
from ogame_bot.planner.auto import (
    AutoConfig,
    AutoRule,
    AutoStepPlanner,
    EnergyRule,
    StorageCostRule,
    StorageFillRule,
)
from ogame_bot.planner.contracts import GameRules


def wire_auto_rules(account: Account, config: AutoConfig, rules: GameRules) -> None:
    """Give the account the auto rules its manifest turns on; none leaves the TOML paths alone.
    The cost rule goes before the fill rule: a step that unblocks a purchase comes first."""
    auto_rules: list[AutoRule] = []
    if config.storage is not None:
        auto_rules.append(StorageCostRule(config.storage, rules))
        auto_rules.append(StorageFillRule(config.storage, rules))
    if config.energy is not None and config.energy.enabled:
        auto_rules.append(EnergyRule(config.energy, rules))
    account.auto_config = config
    if auto_rules:
        account.auto_planner = AutoStepPlanner(auto_rules)

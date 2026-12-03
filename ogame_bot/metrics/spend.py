"""What a tick spent, by category, from the actions the game accepted. Pure."""

import logging
from collections import defaultdict

from ogame_bot.domain.path_runner import TickResult
from ogame_bot.planner.errors import UnknownItemError
from ogame_bot.planner.formulas.costs import units_cost
from ogame_bot.planner.specs import GameRules
from ogame_bot.planner.states import Amounts, QueueKind, queue_of

log = logging.getLogger(__name__)

CATEGORY_OF_QUEUE: dict[QueueKind, str] = {
    QueueKind.BUILDING: "building",
    QueueKind.RESEARCH: "research",
    QueueKind.SHIPYARD: "ships",
}


def tick_spend(result: TickResult, rules: GameRules) -> dict[str, Amounts]:
    """Resources committed this tick per category ("building", "research", "ships").

    Path jobs carry their cost; a standing order is priced from the rules. An item the rules do
    not know is skipped with a warning.
    """
    spend: dict[str, Amounts] = defaultdict(Amounts)
    for job in result.jobs:
        category = _category(rules, job.item)
        if category is not None:
            spend[category] += job.cost
    for order in result.standing:
        category = _category(rules, order.item)
        if category is not None:
            spend[category] += units_cost(rules.spec(order.item), order.amount)
    return dict(spend)


def _category(rules: GameRules, item: str) -> str | None:
    try:
        return CATEGORY_OF_QUEUE[queue_of(rules.spec(item).category)]
    except (UnknownItemError, KeyError, ValueError):
        log.warning("gasto no medido: item desconocido %s", item)
        return None

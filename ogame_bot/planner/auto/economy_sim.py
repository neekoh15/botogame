"""When path heads that wait for resources become affordable, with or without a mine boost."""

import math
from collections.abc import Sequence
from dataclasses import dataclass

from ogame_bot.planner.constants import STORED_RESOURCES
from ogame_bot.planner.paths import StepRef
from ogame_bot.planner.specs import ResourceKind
from ogame_bot.planner.states import Amounts


@dataclass(frozen=True)
class WaitingHead:
    """A head to pay: its `cost` and the earliest second (`not_before`) its queue could start it."""

    ref: StepRef
    cost: Amounts
    not_before: float


@dataclass(frozen=True)
class Boost:
    """Extra income per second (`extra_rate`) that starts `after_s` seconds from now."""

    after_s: float
    extra_rate: Amounts


def ready_times(
    stock: Amounts,
    rate: Amounts,
    heads: Sequence[WaitingHead],
    boost: Boost | None = None,
) -> dict[StepRef, float]:
    """Seconds from now at which each head starts: the later of its `not_before` and the moment
    the stock covers its cost. Heads are paid in order of earliest ready; each payment lowers
    the stock left for the rest. A resource a head needs that never arrives gives `inf`."""
    boost = boost or Boost(0.0, Amounts())
    remaining = list(heads)
    spent = Amounts()
    ready: dict[StepRef, float] = {}
    while remaining:
        times = [_ready_at(stock, spent, rate, boost, head) for head in remaining]
        index = min(range(len(remaining)), key=times.__getitem__)
        head = remaining.pop(index)
        ready[head.ref] = times[index]
        spent = spent + head.cost
    return ready


def _ready_at(
    stock: Amounts, spent: Amounts, rate: Amounts, boost: Boost, head: WaitingHead
) -> float:
    ready = head.not_before
    for resource in STORED_RESOURCES:
        if _of(head.cost, resource) <= 0:
            continue
        need = _of(head.cost, resource) + _of(spent, resource) - _of(stock, resource)
        ready = max(ready, _time_to_accrue(need, _of(rate, resource), boost, resource))
    return ready


def _time_to_accrue(need: float, rate: float, boost: Boost, resource: ResourceKind) -> float:
    """Seconds until `need` has accrued at `rate`, plus the boost's extra after its start."""
    if need <= 0:
        return 0.0
    before_boost = rate * boost.after_s
    if rate > 0 and before_boost >= need:
        return need / rate
    total = rate + _of(boost.extra_rate, resource)
    if total <= 0:
        return math.inf
    return boost.after_s + (need - before_boost) / total


def _of(amounts: Amounts, resource: ResourceKind) -> float:
    return getattr(amounts, resource.value)

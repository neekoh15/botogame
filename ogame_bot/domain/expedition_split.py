"""Multi-slot expeditions: what each free slot takes, evenly across all the expedition slots.

Each expedition takes 1 explorer, the best combat ship and 1 probe, plus min(docked,
ceil(total / slots)) of each cargo type and of the explorers, `total` being what the account owns
(docked plus in flight). Without totals the docked ships are split evenly over the free slots.
"""

import math
from collections.abc import Mapping
from dataclasses import dataclass

from ogame_bot.domain.expedition_policy import PROBE, ExpeditionPlan, ExpeditionPolicy
from ogame_bot.domain.ship_keys import EXPLORER
from ogame_bot.game.contracts import Catalog, FleetStatus, TechId


def _best_combat(
    docked: Mapping[TechId, int], policy: ExpeditionPolicy, catalog: Catalog
) -> TechId | None:
    for key in policy.combat_priority:
        ship = catalog.resolve(key).id
        if docked.get(ship, 0) > 0:
            return ship
    return None


@dataclass(frozen=True)
class _Split:
    """How the shared ships (extra explorers and cargo) are divided between expeditions."""

    slots_left: int
    """Slots still to fill this tick (the even split of what is docked)."""
    per_expedition: Mapping[TechId, int] | None
    """Ships of each type one expedition takes, from the fleet total; None: even split."""


def _shared_amount(ship: TechId, spare: int, held: int, split: _Split) -> int:
    """How many of `ship` to add to an expedition that already holds `held` of it."""
    if split.per_expedition is not None:
        return min(spare, max(0, split.per_expedition.get(ship, 0) - held))
    if split.slots_left <= 1:
        return spare
    return min(spare, max(0 if held else 1, spare // split.slots_left))


def _one_expedition(
    docked: Mapping[TechId, int], split: _Split, policy: ExpeditionPolicy, catalog: Catalog
) -> dict[TechId, int]:
    """Ships for the next expedition out of `docked`."""
    explorer = catalog.resolve(EXPLORER).id
    ships: dict[TechId, int] = {}
    has_explorer = docked.get(explorer, 0) > 0
    if has_explorer:
        ships[explorer] = 1
    combat = _best_combat(docked, policy, catalog)
    if combat is not None:
        ships[combat] = 1
    probe = catalog.resolve(PROBE).id
    if docked.get(probe, 0) > 0:
        ships[probe] = 1
    carries = has_explorer
    for ship in (explorer, *(catalog.resolve(key).id for key in policy.cargo_keys)):
        held = ships.get(ship, 0)
        share = _shared_amount(ship, docked.get(ship, 0) - held, held, split)
        if share > 0:
            ships[ship] = held + share
            carries = carries or ship != explorer
    return ships if carries else {}


def _per_expedition(
    status: FleetStatus, totals: Mapping[TechId, int], policy: ExpeditionPolicy, catalog: Catalog
) -> dict[TechId, int]:
    """Ships of each shared type per expedition: the total over the slots, rounded up."""
    slots = min(status.expeditions_max, status.fleets_max)
    ships = (catalog.resolve(key).id for key in (EXPLORER, *policy.cargo_keys))
    return {
        ship: math.ceil(max(totals.get(ship, 0), status.ships.get(ship, 0)) / slots)
        for ship in ships
    }


def split_expeditions(
    status: FleetStatus,
    free: int,
    policy: ExpeditionPolicy,
    totals: tuple[Catalog, Mapping[TechId, int] | None],
) -> tuple[ExpeditionPlan, ...]:
    catalog, fleet_totals = totals
    per_expedition = (
        _per_expedition(status, fleet_totals, policy, catalog) if fleet_totals is not None else None
    )
    docked = {ship: n for ship, n in status.ships.items() if n > 0}
    plans: list[ExpeditionPlan] = []
    for slots_left in range(free, 0, -1):
        ships = _one_expedition(docked, _Split(slots_left, per_expedition), policy, catalog)
        if not ships:
            break
        plans.append(ExpeditionPlan(ships))
        for ship, count in ships.items():
            docked[ship] -= count
    return tuple(plans)

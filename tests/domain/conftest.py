"""Shared fakes for the domain tests."""

from collections.abc import Mapping

import pytest

from ogame_bot.game.contracts import (
    ActionResult,
    Cost,
    Resources,
    Tech,
    TechCategory,
    TechDetails,
    TechState,
    TechStatus,
)
from ogame_bot.planner.contracts import ItemKey, QueuedJob


class FakeGamePort:
    """Scripted `GamePort`: fixed levels, resources and costs; every action is recorded.

    `calls` holds ("build_building" | "research" | "build_units", key, amount) tuples in order.
    `refuse` makes every action return a not-ok result.
    """

    def __init__(
        self,
        techs: Mapping[ItemKey, Tech],
        levels: Mapping[ItemKey, int] | None = None,
        resources: Resources | None = None,
        costs: Mapping[ItemKey, Cost] | None = None,
    ) -> None:
        self.techs = dict(techs)
        self.levels = dict(levels or {})
        self._resources = resources or Resources()
        self.costs = dict(costs or {})
        self.calls: list[tuple[str, ItemKey, int]] = []
        self.refuse = False

    async def resources(self) -> Resources:
        return self._resources

    async def tech_states(self, category: TechCategory) -> list[TechState]:
        return [
            TechState(tech, self.levels.get(key, 0), TechStatus.AVAILABLE)
            for key, tech in self.techs.items()
            if tech.category == category
        ]

    async def details(self, key: ItemKey) -> TechDetails:
        return TechDetails(self.techs[key], self.costs.get(key, Cost()), max_buildable=1)

    async def queues(self) -> tuple[QueuedJob, ...]:
        return ()

    async def build_building(self, key: ItemKey) -> ActionResult:
        return self._act("build_building", key, 1)

    async def research(self, key: ItemKey) -> ActionResult:
        return self._act("research", key, 1)

    async def build_units(self, key: ItemKey, amount: int) -> ActionResult:
        return self._act("build_units", key, amount)

    def _act(self, name: str, key: ItemKey, amount: int) -> ActionResult:
        self.calls.append((name, key, amount))
        return ActionResult(ok=not self.refuse)


@pytest.fixture
def fake_port() -> FakeGamePort:
    """An empty fake port; tests add techs, levels and costs to it."""
    return FakeGamePort(techs={})

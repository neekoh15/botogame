"""Shared fakes for the domain tests."""

from collections.abc import Mapping

import pytest

from ogame_bot.game.catalog import load_catalog
from ogame_bot.game.contracts import (
    ActionResult,
    Catalog,
    Cost,
    Resources,
    Tech,
    TechCategory,
    TechDetails,
    TechState,
    TechStatus,
)
from ogame_bot.planner.contracts import (
    FormulaConstants,
    GameRules,
    ItemKey,
    ItemSpec,
    QueuedJob,
    UniverseParams,
)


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
        self.queued: tuple[QueuedJob, ...] = ()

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
        return self.queued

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


@pytest.fixture
def make_port(techs):
    """Build a scripted port over the small rules' techs."""

    def build(levels=None, resources=None, queued=()) -> FakeGamePort:
        port = FakeGamePort(techs, levels=levels, resources=resources)
        port.queued = tuple(queued)
        return port

    return build


@pytest.fixture(scope="session")
def catalog() -> Catalog:
    """The bundled technology catalog."""
    return load_catalog()


@pytest.fixture
def rules() -> GameRules:
    """Small rules: a mine, three facilities, two researches, a ship and a defense, with
    requirements between them."""
    specs = [
        ItemSpec("metalMine", TechCategory.BUILDING, Cost(60, 15), factor=1.5),
        ItemSpec("roboticsFactory", TechCategory.BUILDING, Cost(400, 120, 200), factor=2.0),
        ItemSpec("researchLaboratory", TechCategory.BUILDING, Cost(200, 400, 200), factor=2.0),
        ItemSpec("shipyard", TechCategory.BUILDING, Cost(400, 200, 100), factor=2.0),
        ItemSpec("energyTechnology", TechCategory.RESEARCH, Cost(0, 800, 400), factor=2.0),
        ItemSpec(
            "laserTechnology",
            TechCategory.RESEARCH,
            Cost(200, 100),
            factor=2.0,
            requires={"researchLaboratory": 1, "energyTechnology": 2},
        ),
        ItemSpec("fighterLight", TechCategory.SHIP, Cost(3000, 1000), requires={"shipyard": 1}),
        ItemSpec("rocketLauncher", TechCategory.DEFENSE, Cost(2000)),
    ]
    return GameRules(FormulaConstants(), UniverseParams(), {s.key: s for s in specs})


@pytest.fixture
def techs(catalog: Catalog, rules: GameRules) -> dict[str, Tech]:
    """The catalog tech of every item in `rules`, by key."""
    return {key: catalog.resolve(key) for key in rules.items}


@pytest.fixture(scope="session")
def real_rules() -> GameRules:
    """The bundled rules (`formulas.toml`) with default universe speeds."""
    from pathlib import Path

    from ogame_bot.planner.files.formulas_file import load_rules

    file = Path(__file__).parents[2] / "ogame_bot" / "planner" / "data" / "formulas.toml"
    return load_rules(file, UniverseParams())


@pytest.fixture
def make_real_account(catalog, real_rules):
    """Build a one-planet account (id 1, the research planet) over the real rules and catalog.

    Returns `(account, port)` refreshed once; `levels`/`resources` script the port,
    `research_text` and `planet_text` are path files (default: empty paths).
    """
    import asyncio

    from ogame_bot.domain.factory import AccountWiring, build_account
    from ogame_bot.domain.income import NullIncome
    from ogame_bot.domain.manifest import AccountManifest, PlanetEntry
    from ogame_bot.planner.contracts import PathSet, PlayerClass, QueueKind
    from ogame_bot.planner.files.path_file import parse_path

    empty_research = '[path]\nscope = "research"\nversion = 1\n'
    empty_planet = '[path]\nscope = "planet-1"\nversion = 1\n'

    def build(levels=None, resources=None, research_text=empty_research, planet_text=empty_planet):
        techs = {key: catalog.resolve(key) for key in real_rules.items}
        port = FakeGamePort(techs, levels=levels, resources=resources or Resources())
        wiring = AccountWiring(real_rules, catalog, lambda planet_id: port, NullIncome())
        heads = (QueueKind.RESEARCH, QueueKind.BUILDING, QueueKind.SHIPYARD)
        manifest = AccountManifest(
            PlayerClass.DISCOVERER,
            1,
            "research.toml",
            heads,
            (PlanetEntry(1, "1:2:3", 20, "planet-1.toml"),),
        )
        paths = PathSet(parse_path(research_text), {1: parse_path(planet_text)})
        account = build_account(manifest, paths, wiring)
        asyncio.run(account.refresh())
        return account, port

    return build

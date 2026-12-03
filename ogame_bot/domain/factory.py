"""Builds a wired `Account` (planets, items, paths) from a manifest."""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path as FsPath
from typing import Any

from ogame_bot.domain.account import Account
from ogame_bot.domain.allocation import AllocationConfig
from ogame_bot.domain.items import Building, DefenseType, Item, Research, ShipType
from ogame_bot.domain.manifest import AccountManifest, PlanetEntry, load_allocation, load_manifest
from ogame_bot.domain.planet import Planet, PlanetSpot
from ogame_bot.domain.ports import GamePort, ItemContext
from ogame_bot.game.contracts import Catalog, Coords, TechCategory
from ogame_bot.game.errors import UnknownTechError
from ogame_bot.planner.contracts import GameRules, ItemKey, Path, PathSet, PlanetParams
from ogame_bot.planner.errors import DataFileError, PathError
from ogame_bot.planner.files.path_file import load_path
from ogame_bot.planner.protocols import IncomeSource

_ITEM_KINDS: dict[TechCategory, type[Item]] = {
    TechCategory.BUILDING: Building,
    TechCategory.RESEARCH: Research,
    TechCategory.SHIP: ShipType,
    TechCategory.DEFENSE: DefenseType,
}
_COORDS_SEPARATOR = ":"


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
    account = Account(
        manifest.player_class, wiring.rules, manifest.research_planet_id, manifest.head_order
    )
    account.research_path = paths.research
    for entry in manifest.planets:
        planet = _build_planet(entry, account, wiring)
        planet.path = paths.planets.get(entry.id)
        account.add_planet(planet)
        ctx = ItemContext(wiring.rules, planet.levels, planet.port, manifest.player_class)
        _fill(planet.buildings, TechCategory.BUILDING, ctx, wiring.catalog)
        _fill(planet.ships, TechCategory.SHIP, ctx, wiring.catalog)
        _fill(planet.defenses, TechCategory.DEFENSE, ctx, wiring.catalog)
    _fill(account.research, TechCategory.RESEARCH, account.research_context(), wiring.catalog)
    return account


def load_account(manifest_file: FsPath, wiring: AccountWiring) -> Account:
    """Load the manifest and the path files next to it (research and one per planet), check
    that every step's item is known to the rules and the catalog, and `build_account`.

    DataFileError on a bad file (also a bad `[allocation]`, see `load_checked_allocation`);
    PathError on a step whose item is unknown (it would read as level 0 forever and its step
    would never finish)."""
    load_checked_allocation(manifest_file, wiring)
    manifest = load_manifest(manifest_file)
    folder = manifest_file.parent
    research = load_path(folder / manifest.research_path_file)
    planets = {entry.id: load_path(folder / entry.path_file) for entry in manifest.planets}
    for path in (research, *planets.values()):
        _check_items(path, wiring)
    return build_account(manifest, PathSet(research, planets), wiring)


def load_checked_allocation(manifest_file: FsPath, wiring: AccountWiring) -> AllocationConfig:
    """The manifest's `[allocation]`, with every shipyard sink checked to be a ship the rules
    know (combat ships and probes are already refused by the parser). DataFileError otherwise."""
    config = load_allocation(manifest_file)
    for sink in config.shipyard_sinks:
        spec = wiring.rules.items.get(sink.key)
        if spec is None or spec.category is not TechCategory.SHIP:
            raise DataFileError(f"manifest: shipyard sink {sink.key!r} is not a known ship")
    return config


def _build_planet(entry: PlanetEntry, account: Account, wiring: AccountWiring) -> Planet:
    galaxy, system, position = (int(part) for part in entry.coords.split(_COORDS_SEPARATOR))
    spot = PlanetSpot(
        entry.id,
        Coords(galaxy, system, position),
        PlanetParams(position, entry.max_temperature),
    )
    return Planet(spot, account, wiring.port_for(entry.id), wiring.income)


def _fill(
    items: dict[ItemKey, Any], category: TechCategory, ctx: ItemContext, catalog: Catalog
) -> None:
    kind = _ITEM_KINDS[category]
    for tech in catalog.by_category(category):
        if tech.key in ctx.rules.items:
            items[tech.key] = kind(tech.key, tech, ctx.rules.spec(tech.key), ctx)


def _check_items(path: Path, wiring: AccountWiring) -> None:
    for step in path.steps:
        if step.item not in wiring.rules.items:
            raise PathError(f"path {path.scope}: step {step.id}: unknown item {step.item!r}")
        try:
            wiring.catalog.resolve(step.item)
        except UnknownTechError as exc:
            raise PathError(f"path {path.scope}: step {step.id}: {exc}") from exc

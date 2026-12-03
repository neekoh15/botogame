"""The `[allocation]` table of account.toml: defaults, validation, the manifest staying intact."""

import pytest

from ogame_bot.domain.allocation import AllocationConfig, SinkTarget
from ogame_bot.domain.manifest import parse_allocation, parse_manifest
from ogame_bot.planner.errors import DataFileError

MANIFEST = """
player_class = "discoverer"
research_planet_id = 7
research_path_file = "research.toml"
{allocation}
[[planet]]
id = 7
coords = "2:77:11"
max_temperature = 17
path_file = "planet-7.toml"
"""


def _text(allocation: str = "") -> str:
    return MANIFEST.format(allocation=allocation)


def test_missing_section_gives_the_defaults():
    assert parse_allocation(_text()) == AllocationConfig()


def test_section_is_read_and_the_manifest_still_parses():
    text = _text(
        "[allocation]\ntop_score = 50_000_000\ncargo_margin = 0\nmax_find_override = 9000\n"
        'shipyard_sinks = [\n  { key = "recycler", amount = 10 },\n]\n'
    )
    config = parse_allocation(text)
    assert config == AllocationConfig(50_000_000, 0.0, 9000, (SinkTarget("recycler", 10),))
    manifest = parse_manifest(text)
    assert manifest.research_planet_id == 7
    assert [p.id for p in manifest.planets] == [7]


@pytest.mark.parametrize(
    ("body", "message"),
    [
        ('top_score = "big"', "top_score"),
        ("top_score = 0", "top_score"),
        ('cargo_margin = "x"', "cargo_margin"),
        ("cargo_margin = -0.5", "cargo_margin"),
        ("max_find_override = 1.5", "max_find_override"),
        ("shipyard_sinks = 3", "shipyard_sinks"),
        ('shipyard_sinks = [{ key = "recycler" }]', "amount"),
        ('shipyard_sinks = [{ key = "recycler", amount = 0 }]', "amount"),
        ("surprise = 1", "unknown keys"),
        ('shipyard_sinks = [{ key = "cruiser", amount = 5 }]', "combat ships and probes"),
        ('shipyard_sinks = [{ key = "espionageProbe", amount = 5 }]', "combat ships and probes"),
    ],
)
def test_bad_allocation_is_rejected_with_a_clear_error(body, message):
    with pytest.raises(DataFileError, match=message):
        parse_allocation(_text(f"[allocation]\n{body}\n"))

"""`[storage]` / `[energy]` of the manifest, and the reserved `auto.` step ids."""

import pytest

from ogame_bot.domain.manifest import parse_auto_config
from ogame_bot.planner.errors import DataFileError
from ogame_bot.planner.files.path_file import parse_path
from ogame_bot.planner.specs import ResourceKind

_MAX = "max = { metal = 20, crystal = 18, deuterium = 15 }"


def test_missing_tables_turn_both_rules_off() -> None:
    config = parse_auto_config('player_class = "collector"')
    assert config.storage is None
    assert config.energy is None


def test_parses_the_three_caps_and_ratio() -> None:
    config = parse_auto_config(f"[storage]\n{_MAX}\nfill_ratio = 0.9\n[energy]\nenabled = false")
    assert config.storage is not None
    assert config.storage.caps == {
        ResourceKind.METAL: 20,
        ResourceKind.CRYSTAL: 18,
        ResourceKind.DEUTERIUM: 15,
    }
    assert config.storage.fill_ratio == 0.9
    assert config.energy is not None and config.energy.enabled is False


@pytest.mark.parametrize(
    "text",
    [
        "[storage]\nmax = { metal = 20, crystal = 18 }",
        "[storage]\nmax = { metal = 20, crystal = -1, deuterium = 15 }",
        f"[storage]\n{_MAX}\nfill_ratio = 0",
        f"[storage]\n{_MAX}\nfill_ratio = 1.5",
        f"[storage]\n{_MAX}\nextra = 1",
        "[energy]\nenabled = 1",
        "[energy]\nother = true",
    ],
)
def test_invalid_tables_raise(text: str) -> None:
    with pytest.raises(DataFileError):
        parse_auto_config(text)


def test_path_step_with_auto_id_is_refused() -> None:
    text = (
        '[path]\nscope = "p"\nversion = 1\n'
        '[[step]]\nid = "auto.x.1"\nitem = "metal_mine"\nqueue = "building"\ntarget = 1\n'
    )
    with pytest.raises(DataFileError):
        parse_path(text)

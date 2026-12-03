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


def test_economy_table_missing_is_off_and_empty_takes_defaults() -> None:
    assert parse_auto_config('player_class = "collector"').economy is None
    economy = parse_auto_config("[economy]").economy
    assert economy is not None and economy.enabled is True
    assert economy.tolerance_seconds == 0


def test_economy_max_solar_level_defaults_to_25_and_is_read() -> None:
    default = parse_auto_config("[economy]").economy
    assert default is not None and default.max_solar_level == 25
    economy = parse_auto_config("[economy]\nmax_solar_level = 20").economy
    assert economy is not None and economy.max_solar_level == 20


def test_economy_parses_tolerance_minutes_as_seconds() -> None:
    economy = parse_auto_config("[economy]\nenabled = false\ntolerance_minutes = 1.5").economy
    assert economy is not None and economy.enabled is False
    assert economy.tolerance_seconds == 90


@pytest.mark.parametrize(
    "text",
    [
        "[economy]\nmax_solar_level = 0",
        "[economy]\nmax_solar_level = -3",
        "[economy]\nmax_solar_level = true",
        "[economy]\nmax_solar_level = 2.5",
        "[economy]\ntolerance_minutes = -1",
        "[economy]\ntolerance_minutes = true",
        "[economy]\nenabled = 1",
        "[economy]\nother = 1",
    ],
)
def test_invalid_economy_table_raises(text: str) -> None:
    with pytest.raises(DataFileError):
        parse_auto_config(text)

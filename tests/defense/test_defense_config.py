import pytest

from ogame_bot.config import ConfigError, settings_from_env
from ogame_bot.defense.config import DefenseMode


def test_reads_overrides():
    env = {
        "OGAME_DEFENSE_MODE": "ACT",
        "OGAME_DEFENSE_DEPART_BEFORE_S": "120",
        "OGAME_DEFENSE_LAND_AFTER_S": "300",
        "OGAME_DEFENSE_DRILL": "true",
    }
    cfg = settings_from_env(env).defense
    assert (cfg.mode, cfg.depart_before_s, cfg.land_after_s, cfg.drill) == (
        DefenseMode.ACT,
        120,
        300,
        True,
    )


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("OGAME_DEFENSE_MODE", "panic"),
        ("OGAME_DEFENSE_ACT_WINDOW_S", "0"),
        ("OGAME_DEFENSE_ACT_WINDOW_S", "abc"),
        ("OGAME_DEFENSE_ACT_WINDOW_S", "150"),
        ("OGAME_DEFENSE_DEPART_BEFORE_S", "119"),
        ("OGAME_DEFENSE_DEPART_BEFORE_S", "301"),
        ("OGAME_DEFENSE_LAND_AFTER_S", "60"),
    ],
)
def test_rejects_invalid(name, value):
    with pytest.raises(ConfigError, match=name):
        settings_from_env({name: value})

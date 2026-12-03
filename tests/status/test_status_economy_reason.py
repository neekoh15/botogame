"""The Spanish reason of an economy pull-forward step."""

from ogame_bot.planner.auto.contracts import AutoReason, AutoStep
from ogame_bot.planner.paths import PathStep
from ogame_bot.planner.states import QueueKind
from ogame_bot.status.auto_reason import auto_reason


def _name(key: str) -> str:
    return f"<{key}>"


def _step(saved: float | None) -> AutoStep:
    step = PathStep("auto.metal_mine.5", "metal_mine", QueueKind.BUILDING, 5)
    return AutoStep(1, step, AutoReason.ECONOMY_PULL_FORWARD, "robotics_factory", 7, saved)


def test_names_the_served_head_with_its_level() -> None:
    text = auto_reason(_step(None), _name)
    assert "<robotics_factory> 7" in text


def test_time_saved_shown_only_when_positive() -> None:
    assert "~" in auto_reason(_step(600), _name)
    assert "~" not in auto_reason(_step(0), _name)
    assert "~" not in auto_reason(_step(None), _name)

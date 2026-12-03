"""Defense settings: stage, act window and the depart/land timing, validated on construction."""

from dataclasses import dataclass
from enum import StrEnum

DEFAULT_ACT_WINDOW_S = 600
DEFAULT_DEPART_BEFORE_S = 180
DEFAULT_LAND_AFTER_S = 180
MIN_TIMING_S = 120
MAX_TIMING_S = 300


class DefenseMode(StrEnum):
    """Stage: `off` does nothing, `detect` only logs, `act` sends fleets."""

    OFF = "off"
    DETECT = "detect"
    ACT = "act"


@dataclass(frozen=True)
class DefenseConfig:
    """Act within `act_window_s` of impact; depart `depart_before_s` before, land after.

    `land_after_s` is the landing delay after impact. Raises ValueError when the window is not
    positive or a timing is outside 120..300.
    """

    mode: DefenseMode = DefenseMode.DETECT
    act_window_s: int = DEFAULT_ACT_WINDOW_S
    depart_before_s: int = DEFAULT_DEPART_BEFORE_S
    land_after_s: int = DEFAULT_LAND_AFTER_S
    drill: bool = False

    def __post_init__(self) -> None:
        if self.act_window_s <= 0:
            raise ValueError(f"OGAME_DEFENSE_ACT_WINDOW_S must be > 0, got {self.act_window_s}")
        if self.act_window_s < self.depart_before_s:
            raise ValueError(
                f"OGAME_DEFENSE_ACT_WINDOW_S ({self.act_window_s}) must be >= "
                f"OGAME_DEFENSE_DEPART_BEFORE_S ({self.depart_before_s})"
            )
        for name, value in (
            ("OGAME_DEFENSE_DEPART_BEFORE_S", self.depart_before_s),
            ("OGAME_DEFENSE_LAND_AFTER_S", self.land_after_s),
        ):
            if not MIN_TIMING_S <= value <= MAX_TIMING_S:
                raise ValueError(f"{name} must be {MIN_TIMING_S}..{MAX_TIMING_S}, got {value}")

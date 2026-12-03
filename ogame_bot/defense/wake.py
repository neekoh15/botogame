"""Pure timing: when the defense needs to look again, from server-relative seconds only."""

from collections.abc import Sequence

from ogame_bot.defense.config import DefenseConfig
from ogame_bot.defense.model import Threat
from ogame_bot.game.contracts import EventSnapshot, FleetEvent

LANDING_MARGIN_S = 3.0
"""Seconds after an own fleet lands before looking again (so it is already back home)."""


def wake_in(
    threats: Sequence[Threat],
    landings: Sequence[FleetEvent],
    snapshot: EventSnapshot,
    config: DefenseConfig,
) -> float | None:
    """Seconds until the soonest moment worth a look, or None when there is no threat.

    Per threat: depart time (impact - depart_before_s), the start of the act window, and the
    landing time (impact + land_after_s); plus each own landing that arrives before the last
    impact. Moments already past are dropped. All values come from `snapshot.server_time`
    and the threats' `seconds_to_impact`, never from the local clock.
    """
    if not threats:
        return None
    moments: list[float] = []
    for threat in threats:
        impact = threat.seconds_to_impact
        moments += [
            impact - config.depart_before_s,
            impact - config.act_window_s,
            impact + config.land_after_s,
        ]
    last_impact = max(t.seconds_to_impact for t in threats)
    for landing in landings:
        arrives_in = float(landing.arrival - snapshot.server_time)
        if arrives_in < last_impact:
            moments.append(arrives_in + LANDING_MARGIN_S)
    ahead = [m for m in moments if m > 0]
    return min(ahead) if ahead else None

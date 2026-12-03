"""Production per second of a planet, estimated from the stock seen tick after tick.

Pure: no clock and no game. An interval where something was spent or a return dropped resources
in is not income, so it is thrown away instead of averaged in.
"""

from dataclasses import dataclass, replace

from ogame_bot.planner.contracts import Amounts

MIN_INTERVAL_SECONDS = 20.0
"""Shorter intervals are too noisy (the stock is rounded to whole units): wait for more time."""
SMOOTHING = 0.3
"""Weight of the newest sample in the moving average."""
MIN_SAMPLES = 2
"""Clean intervals needed before the estimate is shown."""
JUMP_FACTOR = 5.0
"""A sample this many times the current estimate is a deposit (a returning expedition)."""
_STOCK_TOLERANCE = 1.0
"""Whole units: below this a stock drop is rounding, not spending."""


@dataclass(frozen=True)
class _Track:
    at: float
    stock: Amounts
    rate: Amounts = Amounts()
    samples: int = 0


def _components(amounts: Amounts) -> tuple[float, float, float]:
    return amounts.metal, amounts.crystal, amounts.deuterium


def _spent(before: Amounts, after: Amounts) -> bool:
    return any(
        new < old - _STOCK_TOLERANCE
        for old, new in zip(_components(before), _components(after), strict=True)
    )


def _jumped(rate: Amounts, sample: Amounts) -> bool:
    return any(
        known > 0 and new > known * JUMP_FACTOR
        for known, new in zip(_components(rate), _components(sample), strict=True)
    )


def _blend(rate: Amounts, sample: Amounts, first: bool) -> Amounts:
    if first:
        return sample
    return rate.scale(1 - SMOOTHING) + sample.scale(SMOOTHING)


class ProductionEstimator:
    """Moving average of the income per second, one track per key (a planet id)."""

    def __init__(self) -> None:
        self._tracks: dict[int, _Track] = {}

    def observe(self, key: int, now: float, stock: Amounts, *, tainted: bool = False) -> None:
        """Feed the stock seen at `now`. `tainted` says the interval since the last
        observation had spending or a deposit the caller knows about."""
        track = self._tracks.get(key)
        if track is None:
            self._tracks[key] = _Track(now, stock)
            return
        if tainted or now < track.at or _spent(track.stock, stock):
            self._tracks[key] = replace(track, at=now, stock=stock)
            return
        elapsed = now - track.at
        if elapsed < MIN_INTERVAL_SECONDS:
            return
        sample = (stock - track.stock).scale(1 / elapsed)
        if _jumped(track.rate, sample):
            self._tracks[key] = replace(track, at=now, stock=stock)
            return
        rate = _blend(track.rate, sample, track.samples == 0)
        self._tracks[key] = _Track(now, stock, rate, track.samples + 1)

    def rate(self, key: int) -> Amounts | None:
        """Income per second, or None while there are fewer than `MIN_SAMPLES` clean intervals."""
        track = self._tracks.get(key)
        if track is None or track.samples < MIN_SAMPLES:
            return None
        return track.rate

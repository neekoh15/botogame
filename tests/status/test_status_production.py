"""ProductionEstimator: income per second from the stock seen between ticks."""

import pytest

from ogame_bot.planner.contracts import Amounts
from ogame_bot.status.production import ProductionEstimator


def _stock(seconds: float, base: float = 0.0, spent: float = 0.0) -> Amounts:
    """Stock after `seconds` of income (0.1 metal, 0.05 crystal, 0.01 deuterium per second)."""
    return Amounts(base + 0.1 * seconds - spent, base + 0.05 * seconds, base + 0.01 * seconds)


def _feed(estimator, ticks):
    for now, stock, *tainted in ticks:
        estimator.observe(1, now, stock, tainted=bool(tainted and tainted[0]))


def test_estimate_needs_a_couple_of_clean_intervals():
    est = ProductionEstimator()
    _feed(est, [(0, _stock(0)), (60, _stock(60))])
    assert est.rate(1) is None
    _feed(est, [(120, _stock(120))])
    rate = est.rate(1)
    assert rate is not None
    assert rate.metal == pytest.approx(0.1)
    assert rate.deuterium == pytest.approx(0.01)


def test_interval_with_spending_is_ignored():
    est = ProductionEstimator()
    _feed(est, [(0, _stock(0)), (60, _stock(60)), (120, _stock(120))])
    # a build took 5000 metal: the stock fell, so that interval says nothing about income
    _feed(est, [(180, _stock(180, spent=5000)), (240, _stock(240, spent=5000))])
    rate = est.rate(1)
    assert rate is not None
    assert rate.metal == pytest.approx(0.1)


def test_tainted_interval_is_ignored_even_when_the_stock_rose():
    est = ProductionEstimator()
    _feed(est, [(0, _stock(0)), (60, _stock(60)), (120, _stock(120))])
    _feed(est, [(180, _stock(180, base=9000), True)])  # an expedition came back
    _feed(est, [(240, _stock(240, base=9000))])
    rate = est.rate(1)
    assert rate is not None
    assert rate.metal == pytest.approx(0.1)


def test_unflagged_deposit_is_ignored_as_a_jump():
    est = ProductionEstimator()
    _feed(est, [(0, _stock(0)), (60, _stock(60)), (120, _stock(120))])
    _feed(est, [(180, _stock(180, base=90_000)), (240, _stock(240, base=90_000))])
    rate = est.rate(1)
    assert rate is not None
    assert rate.metal == pytest.approx(0.1)


def test_a_too_short_interval_waits_for_more_time():
    est = ProductionEstimator()
    _feed(est, [(0, _stock(0)), (5, _stock(5)), (10, _stock(10))])
    assert est.rate(1) is None

"""ready_times: when waiting heads become affordable, paying in order, with an optional boost."""

import math

from ogame_bot.planner.auto.economy_sim import Boost, WaitingHead, ready_times
from ogame_bot.planner.paths import StepRef
from ogame_bot.planner.states import Amounts

A, B = StepRef("planet-1", "a"), StepRef("planet-1", "b")


def test_covered_head_is_ready_at_not_before():
    heads = [WaitingHead(A, Amounts(100), 0.0), WaitingHead(B, Amounts(100), 50.0)]
    assert ready_times(Amounts(500), Amounts(), heads) == {A: 0.0, B: 50.0}


def test_ready_is_the_later_of_not_before_and_payable():
    heads = [WaitingHead(A, Amounts(200), 10.0), WaitingHead(B, Amounts(200), 500.0)]
    # A is payable at 100 s (stock 100, +1/s); B at 500 s because of not_before.
    out = ready_times(Amounts(100), Amounts(1), heads[:1])
    assert out == {A: 100.0}
    out = ready_times(Amounts(1000), Amounts(1), heads[1:])
    assert out == {B: 500.0}


def test_heads_sharing_a_resource_become_ready_one_after_the_other():
    heads = [WaitingHead(A, Amounts(0, 0, 100), 0.0), WaitingHead(B, Amounts(0, 0, 100), 0.0)]
    out = ready_times(Amounts(0, 0, 0), Amounts(0, 0, 1), heads)
    assert sorted(out.values()) == [100.0, 200.0]


def test_earliest_ready_head_is_paid_first():
    heads = [WaitingHead(A, Amounts(300), 0.0), WaitingHead(B, Amounts(100), 0.0)]
    out = ready_times(Amounts(0), Amounts(1), heads)
    assert out == {B: 100.0, A: 400.0}


def test_boost_speeds_only_the_shortfall_after_it_starts():
    heads = [WaitingHead(A, Amounts(300), 0.0)]
    boost = Boost(100.0, Amounts(1))
    # 100 s at 1/s gives 100; the remaining 200 accrues at 2/s -> 100 s more.
    assert ready_times(Amounts(0), Amounts(1), heads, boost) == {A: 200.0}
    # Affordable before the boost starts: the boost changes nothing.
    assert ready_times(Amounts(0), Amounts(1), [WaitingHead(A, Amounts(50), 0.0)], boost) == {
        A: 50.0
    }


def test_boost_alone_pays_a_resource_with_no_income():
    heads = [WaitingHead(A, Amounts(100), 0.0)]
    assert ready_times(Amounts(0), Amounts(), heads, Boost(60.0, Amounts(2))) == {A: 110.0}


def test_resource_with_no_income_is_infinite():
    heads = [WaitingHead(A, Amounts(0, 0, 10), 0.0)]
    assert ready_times(Amounts(), Amounts(5, 5, 0), heads) == {A: math.inf}

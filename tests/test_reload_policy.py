import pytest

from ogame_bot.reload_policy import (
    EXIT_FATAL,
    Action,
    Backoff,
    Debouncer,
    decide_on_exit,
    files_changed,
)


def test_crashes_back_off_in_sequence_and_hold_at_the_last_delay():
    backoff = Backoff()
    delays = [decide_on_exit(1, 1.0, backoff).delay for _ in range(6)]
    assert delays == [10.0, 30.0, 60.0, 300.0, 300.0, 300.0]


def test_backoff_resets_after_a_stable_run():
    backoff = Backoff()
    decide_on_exit(1, 1.0, backoff)
    decide_on_exit(1, 1.0, backoff)
    assert decide_on_exit(1, 400.0, backoff).delay == 10.0


@pytest.mark.parametrize(
    ("code", "action", "exit_code"),
    [(0, Action.STOP, 0), (EXIT_FATAL, Action.STOP, EXIT_FATAL), (1, Action.RELAUNCH, 0)],
)
def test_exit_code_decides_stop_or_relaunch(code, action, exit_code):
    decision = decide_on_exit(code, 1.0, Backoff())
    assert (decision.action, decision.exit_code) == (action, exit_code)


def test_debounce_fires_once_after_changes_go_quiet():
    debouncer = Debouncer(quiet=3.0)
    debouncer.note_change(0.0)
    assert not debouncer.fire_if_quiet(2.0)
    debouncer.note_change(2.5)  # a later change extends the window
    assert not debouncer.fire_if_quiet(5.0)
    assert debouncer.fire_if_quiet(5.5)
    assert not debouncer.fire_if_quiet(10.0)


def test_files_changed_sees_touch_add_and_remove():
    base = {"a.py": 1, "b.py": 1}
    assert not files_changed(base, dict(base))
    assert files_changed(base, {"a.py": 2, "b.py": 1})
    assert files_changed(base, {**base, "c.py": 1})
    assert files_changed(base, {"a.py": 1})

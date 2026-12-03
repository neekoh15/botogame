import os
from pathlib import Path

from ogame_bot.reload_policy import EXIT_FATAL
from ogame_bot.reload_process import make_change_detector
from ogame_bot.reload_supervisor import GRACEFUL_STOP_TIMEOUT_SECONDS, ReloadSupervisor


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds


class FakeChild:
    """Exits with `code` once `lifetime` seconds passed; `stubborn` ignores the stop request."""

    def __init__(
        self,
        clock: FakeClock,
        code: int = 1,
        lifetime: float | None = None,
        stubborn: bool = False,
    ) -> None:
        self._clock = clock
        self._code = code
        self._end = None if lifetime is None else clock.now + lifetime
        self._stubborn = stubborn
        self.stop_requested = False
        self.killed = False

    def poll(self) -> int | None:
        if self.killed:
            return -9
        if self.stop_requested and not self._stubborn:
            return 0
        if self._end is not None and self._clock.now >= self._end:
            return self._code
        return None

    def request_stop(self) -> None:
        self.stop_requested = True

    def kill(self) -> None:
        self.killed = True


def _supervisor(clock, make_child, changes=lambda: False):
    launched: list[FakeChild] = []

    def launch():
        child = make_child(len(launched))
        launched.append(child)
        return child

    return ReloadSupervisor(launch, changes, clock, clock.sleep), launched


def test_several_changes_in_the_window_cause_one_graceful_restart():
    clock = FakeClock()
    pending = [4.0, 6.0]  # two touches of one land

    def changes() -> bool:
        if pending and clock.now >= pending[0]:
            pending.pop(0)
            return True
        return False

    def make_child(index):
        return FakeChild(clock, code=0, lifetime=5.0) if index else FakeChild(clock)

    supervisor, launched = _supervisor(clock, make_child, changes)
    assert supervisor.run() == 0
    assert len(launched) == 2
    assert launched[0].stop_requested and not launched[0].killed


def test_crash_relaunches_after_backoff_then_fatal_stops():
    clock = FakeClock()
    codes = [1, 1, EXIT_FATAL]
    supervisor, launched = _supervisor(
        clock, lambda i: FakeChild(clock, code=codes[i], lifetime=1.0)
    )
    assert supervisor.run() == EXIT_FATAL
    assert len(launched) == 3
    assert clock.now >= 10.0 + 30.0  # waited the first two backoff delays


def test_child_ignoring_the_stop_request_is_killed_after_the_timeout():
    clock = FakeClock()
    calls = []

    def changes() -> bool:
        calls.append(1)
        return len(calls) == 1

    def make_child(index):
        if index == 0:
            return FakeChild(clock, stubborn=True)
        return FakeChild(clock, code=0, lifetime=1.0)

    supervisor, launched = _supervisor(clock, make_child, changes)
    assert supervisor.run() == 0
    assert launched[0].killed
    assert clock.now >= GRACEFUL_STOP_TIMEOUT_SECONDS


def test_ctrl_c_stops_the_child_gracefully_and_returns():
    clock = FakeClock()
    ticks = []

    def interrupting_sleep(seconds: float) -> None:
        ticks.append(seconds)
        if len(ticks) == 3:
            raise KeyboardInterrupt
        clock.sleep(seconds)

    launched = []

    def launch():
        launched.append(FakeChild(clock))
        return launched[-1]

    supervisor = ReloadSupervisor(launch, lambda: False, clock, interrupting_sleep)
    assert supervisor.run() == 0
    assert launched[0].stop_requested


def test_change_detector_watches_only_matching_files_and_skips_ignored_dirs(tmp_path: Path):
    (tmp_path / "pkg" / "__pycache__").mkdir(parents=True)
    (tmp_path / "pkg" / "a.py").write_text("x = 1")
    detect = make_change_detector([(tmp_path / "pkg", ".py")])
    assert not detect()
    (tmp_path / "pkg" / "__pycache__" / "a.py").write_text("junk")
    (tmp_path / "pkg" / "notes.txt").write_text("junk")
    assert not detect()
    (tmp_path / "pkg" / "b.py").write_text("y = 2")
    assert detect()
    assert not detect()
    os.utime(tmp_path / "pkg" / "a.py", ns=(1, 1))
    assert detect()

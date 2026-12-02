"""JsonProgressRecorder: round trip through the file and restore into an account."""

import pytest

from ogame_bot.domain.progress_store import JsonProgressRecorder
from ogame_bot.planner.contracts import StepRef


def test_records_survive_a_reload(tmp_path):
    file = tmp_path / "progress.json"
    recorder = JsonProgressRecorder(file)
    recorder.record_done(StepRef("research", "r1"))
    recorder.record_units(StepRef("planet-1", "s1"), 3)
    recorder.record_units(StepRef("planet-1", "s1"), 2)
    reloaded = JsonProgressRecorder(file)
    assert reloaded.progress.done == {StepRef("research", "r1")}
    assert reloaded.progress.units_built == {StepRef("planet-1", "s1"): 5}


def test_absent_file_starts_empty(tmp_path):
    recorder = JsonProgressRecorder(tmp_path / "progress.json")
    assert recorder.progress.done == frozenset()
    assert recorder.progress.units_built == {}


def test_restore_into_loads_the_account_progress(make_real_account, tmp_path):
    file = tmp_path / "progress.json"
    recorder = JsonProgressRecorder(file)
    recorder.record_done(StepRef("research", "r1"))
    recorder.record_units(StepRef("planet-1", "s1"), 4)
    account, _ = make_real_account()
    JsonProgressRecorder(file).restore_into(account)
    assert StepRef("research", "r1") in account.research_progress.done
    assert account.planet(1).progress.units_built[StepRef("planet-1", "s1")] == 4


def test_failed_write_leaves_the_old_file_intact(tmp_path, monkeypatch):
    file = tmp_path / "progress.json"
    recorder = JsonProgressRecorder(file)
    recorder.record_done(StepRef("research", "r1"))

    def broken_replace(src, dst):
        raise OSError("disk full")

    monkeypatch.setattr("ogame_bot.planner.files.progress_file.os.replace", broken_replace)
    with pytest.raises(OSError):
        recorder.record_done(StepRef("research", "r2"))
    monkeypatch.undo()
    assert JsonProgressRecorder(file).progress.done == {StepRef("research", "r1")}

"""Auto step ids: accepted by PathStep, told apart from the ids in the real path files."""

from pathlib import Path as FsPath

from ogame_bot.planner.files.path_file import load_path
from ogame_bot.planner.paths import PathStep, StepRef, auto_step_id, is_auto
from ogame_bot.planner.states import QueueKind

PATHS_DIR = FsPath(__file__).resolve().parents[2] / "paths" / "s279-en"


def test_auto_id_is_a_valid_step_id_and_recognised() -> None:
    step = PathStep(auto_step_id("metalStorage", 3), "metalStorage", QueueKind.BUILDING, 3)
    assert is_auto(StepRef("planet-7", step.id))


def test_no_id_in_path_files_is_auto() -> None:
    files = [f for f in PATHS_DIR.glob("*.toml") if f.name != "account.toml"]
    assert files
    for file in files:
        path = load_path(file)
        assert path.steps
        assert not any(is_auto(StepRef(path.scope, s.id)) for s in path.steps)

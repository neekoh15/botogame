"""Path, manifest and progress files: round trips and rejections."""

import pytest

from ogame_bot.planner.errors import DataFileError
from ogame_bot.planner.files.manifest_file import load_manifest, parse_manifest
from ogame_bot.planner.files.path_file import dump_path, load_path, parse_path, save_path
from ogame_bot.planner.files.progress_file import (
    dump_progress,
    load_progress,
    parse_progress,
    save_progress,
)
from ogame_bot.planner.paths import Path, PathSetProgress, PathStep, StepRef
from ogame_bot.planner.states import DEFAULT_HEAD_ORDER, QueueKind

HEADER = '[path]\nscope = "planet-7"\nversion = 1\n'
STEP = '\n[[step]]\nid = "b001"\nitem = "metalMine"\nqueue = "building"\ntarget = 10\n'

MANIFEST = """
player_class = "discoverer"
research_planet_id = 7
research_path_file = "research.toml"

[[planet]]
id = 7
coords = "1:234:8"
max_temperature = 47
path_file = "planet-7.toml"
"""


def _sample_path() -> Path:
    return Path(
        scope="planet-7",
        version=2,
        steps=(
            PathStep("b001", "metalMine", QueueKind.BUILDING, 10, phase="opening", note='a "q"'),
            PathStep(
                "s001",
                "smallCargo",
                QueueKind.SHIPYARD,
                20,
                after=(StepRef("planet-7", "b001"), StepRef("research", "r003")),
            ),
        ),
    )


def test_path_round_trip_with_after_and_text(tmp_path):
    path = _sample_path()
    assert parse_path(dump_path(path)) == path
    file = tmp_path / "nested" / "planet-7.toml"
    save_path(path, file)
    assert load_path(file) == path


def test_path_bare_after_resolves_to_own_scope():
    text = HEADER + STEP + STEP.replace("b001", "b002") + 'after = ["b001"]\n'
    assert parse_path(text).steps[1].after == (StepRef("planet-7", "b001"),)


@pytest.mark.parametrize(
    "text",
    [
        HEADER + STEP + '\n[[standing]]\nid = "s1"\nitem = "smallCargo"\nmode = "surplus"\n',
        HEADER + "colour = 1\n" + STEP,
        HEADER + STEP + "extra = 1\n",
        HEADER + STEP + STEP,
        HEADER + STEP.replace('"building"', '"nope"'),
        HEADER + STEP.replace("10", "0"),
        HEADER + STEP + 'after = ["a:b:c"]\n',
        "[path]\nversion = 1\n",
        "not toml [",
    ],
    ids=[
        "standing",
        "unknown-top-key",
        "unknown-step-key",
        "duplicate-id",
        "bad-queue",
        "bad-target",
        "bad-ref",
        "no-scope",
        "invalid-toml",
    ],
)
def test_path_rejections(text):
    with pytest.raises(DataFileError):
        parse_path(text)


def test_manifest_defaults_and_position():
    manifest = parse_manifest(MANIFEST)
    assert manifest.head_order == DEFAULT_HEAD_ORDER
    assert manifest.planets[0].position == 8
    assert manifest.research_planet_id == 7


def test_manifest_custom_head_order(tmp_path):
    file = tmp_path / "account.toml"
    file.write_text('head_order = ["shipyard", "research", "building"]\n' + MANIFEST, "utf-8")
    assert load_manifest(file).head_order == (
        QueueKind.SHIPYARD,
        QueueKind.RESEARCH,
        QueueKind.BUILDING,
    )


@pytest.mark.parametrize(
    "text",
    [
        MANIFEST.replace("1:234:8", "1:234"),
        MANIFEST.replace("1:234:8", "1:234:16"),
        MANIFEST.replace("research_planet_id = 7", "research_planet_id = 9"),
        MANIFEST.replace("discoverer", "pirate"),
        MANIFEST + MANIFEST[MANIFEST.index("[[planet]]") :],
        MANIFEST + "surprise = 1\n",
    ],
    ids=["short-coords", "slot-16", "lab-missing", "bad-class", "dup-planet", "unknown-key"],
)
def test_manifest_rejections(text):
    with pytest.raises(DataFileError):
        parse_manifest(text)


def test_progress_round_trip(tmp_path):
    progress = PathSetProgress(
        done=frozenset({StepRef("research", "r001"), StepRef("planet-7", "b001")}),
        units_built={StepRef("planet-7", "s003"): 12},
    )
    assert parse_progress(dump_progress(progress)) == progress
    file = tmp_path / "sub" / "progress.json"
    save_progress(progress, file)
    assert load_progress(file) == progress


def test_progress_missing_file_is_empty(tmp_path):
    assert load_progress(tmp_path / "progress.json") == PathSetProgress()


@pytest.mark.parametrize(
    "text",
    [
        '{"done": ["b001"]}',
        '{"done": "x"}',
        '{"units_built": {"research:r1": -1}}',
        "[",
        '{"x": 1}',
    ],
)
def test_progress_rejections(text):
    with pytest.raises(DataFileError):
        parse_progress(text)


def test_path_round_trip_with_awkward_text():
    note = 'smile \U0001f600 back\\slash "quote"\nnew line \x7f tab\t'
    step = PathStep("r1", "energyTechnology", QueueKind.RESEARCH, 2, note=note)
    path = Path("research", 1, (step,))
    assert parse_path(dump_path(path)) == path

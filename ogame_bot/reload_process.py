"""Real-world adapters for the reload supervisor: the child process and the file watcher."""

import os
import signal
import subprocess
import sys
from collections.abc import Callable, Iterable
from pathlib import Path

from ogame_bot.reload_policy import FileStamps, files_changed

PROJECT_ROOT = Path(__file__).resolve().parents[1]
WATCHED = ((PROJECT_ROOT / "ogame_bot", ".py"), (PROJECT_ROOT / "paths", ".toml"))
IGNORED_DIRS = frozenset({"__pycache__", "logs", ".claude", "worktrees", ".git"})
IS_WINDOWS = sys.platform == "win32"


class PopenChild:
    """The bot as a child process; on Windows it gets its own group to receive CTRL_BREAK."""

    def __init__(self, args: list[str]) -> None:
        flags = subprocess.CREATE_NEW_PROCESS_GROUP if IS_WINDOWS else 0
        self._proc = subprocess.Popen(args, cwd=PROJECT_ROOT, creationflags=flags)

    def poll(self) -> int | None:
        return self._proc.poll()

    def request_stop(self) -> None:
        self._proc.send_signal(signal.CTRL_BREAK_EVENT if IS_WINDOWS else signal.SIGTERM)

    def kill(self) -> None:
        self._proc.kill()
        self._proc.wait()


def launch_bot() -> PopenChild:
    return PopenChild([sys.executable, "-m", "ogame_bot"])


def snapshot(watched: Iterable[tuple[Path, str]] = WATCHED) -> FileStamps:
    """Modification time of every watched file, skipping ignored directories."""
    stamps: dict[str, int] = {}
    for root, suffix in watched:
        for folder, dirs, files in os.walk(root):
            dirs[:] = [name for name in dirs if name not in IGNORED_DIRS]
            for name in files:
                if name.endswith(suffix):
                    _stamp(os.path.join(folder, name), stamps)
    return stamps


def _stamp(path: str, stamps: dict[str, int]) -> None:
    try:
        stamps[path] = os.stat(path).st_mtime_ns
    except FileNotFoundError:  # deleted between listing and stat
        pass


def make_change_detector(
    watched: Iterable[tuple[Path, str]] = WATCHED,
) -> Callable[[], bool]:
    """A function that returns True each time the watched files differ from the last call."""
    roots = tuple(watched)
    last = snapshot(roots)

    def detect() -> bool:
        nonlocal last
        current = snapshot(roots)
        changed = files_changed(last, current)
        last = current
        return changed

    return detect

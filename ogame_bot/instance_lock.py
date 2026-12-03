"""Single-instance guard: an exclusive OS lock on a file next to the browser profile."""

import sys
from pathlib import Path
from typing import IO

LOCK_SUFFIX = ".lock"


def lock_file_for(profile_dir: Path) -> Path:
    """The lock sits beside the profile folder (not inside it, Chrome owns that one)."""
    return profile_dir.with_name(profile_dir.name + LOCK_SUFFIX)


class InstanceLock:
    """Held for the life of the process; the OS frees it if the process dies."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._handle: IO[bytes] | None = None

    def acquire(self) -> bool:
        """True if this process now holds the lock, False if another one does."""
        self._path.parent.mkdir(parents=True, exist_ok=True)
        handle = open(self._path, "a+b")  # noqa: SIM115 - kept open on purpose
        if not _try_lock(handle):
            handle.close()
            return False
        self._handle = handle
        return True

    def release(self) -> None:
        if self._handle is None:
            return
        self._handle.close()  # closing the descriptor drops the OS lock
        self._handle = None


if sys.platform == "win32":
    import msvcrt

    def _try_lock(handle: IO[bytes]) -> bool:
        try:
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            return False
        return True
else:
    import fcntl

    def _try_lock(handle: IO[bytes]) -> bool:
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return False
        return True

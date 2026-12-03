"""Tail of the bot log file: reads from the end, so a large log costs nothing."""

from pathlib import Path

MAX_LINES = 2000
_BLOCK = 8192


def tail_lines(path: Path, n: int) -> list[str]:
    """The last `n` (at most `MAX_LINES`) lines of `path`; empty when it does not exist."""
    n = max(0, min(n, MAX_LINES))
    if n == 0 or not path.is_file():
        return []
    data = b""
    with path.open("rb") as handle:
        position = handle.seek(0, 2)
        while position > 0 and data.count(b"\n") <= n:
            step = min(_BLOCK, position)
            position -= step
            handle.seek(position)
            data = handle.read(step) + data
    lines = data.decode("utf-8", errors="replace").splitlines()
    return lines[-n:]

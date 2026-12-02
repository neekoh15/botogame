"""Command line of the planner: `python -m ogame_bot.planner check ...`."""

import argparse
from collections.abc import Sequence
from pathlib import Path as FsPath

from ogame_bot.planner.files.formulas_file import DEFAULT_FORMULAS_PATH


def build_parser() -> argparse.ArgumentParser:
    """Argument parser with the `check` subcommand."""
    parser = argparse.ArgumentParser(prog="python -m ogame_bot.planner", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("check", help="check the account's paths and project a timeline")
    check.add_argument(
        "--manifest",
        type=FsPath,
        required=True,
        help="account.toml (read with files.manifest_file)",
    )
    check.add_argument("--snapshot", type=FsPath, required=True, help="snapshot JSON")
    check.add_argument("--server-data", type=FsPath, required=True, help="serverData.xml")
    check.add_argument("--formulas", type=FsPath, default=DEFAULT_FORMULAS_PATH)
    check.add_argument("--out", type=FsPath, default=None, help="write the markdown here")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run the command; exit code 0 when the check is ok, 1 when it found errors, 2 on bad
    input files (DataFileError)."""
    args = build_parser().parse_args(argv)
    raise NotImplementedError(f"command {args.command!r} is not implemented yet")


if __name__ == "__main__":
    raise SystemExit(main())

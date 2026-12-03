"""File adapters of the metrics: append-only JSON lines, the ledger state and the daily files."""

import json
import logging
from collections.abc import Mapping
from datetime import date
from pathlib import Path
from typing import Any

from ogame_bot.metrics.ledger import LedgerState

log = logging.getLogger(__name__)

ENCODING = "utf-8"


class JsonlWriter:
    """Appends one JSON object per line; never rewrites the file."""

    def __init__(self, path: Path) -> None:
        self._path = path

    def write(self, record: Mapping[str, Any]) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with self._path.open("a", encoding=ENCODING) as handle:
            handle.write(json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n")


class JsonStateStore:
    """The ledger state as one small JSON file, replaced on each save."""

    def __init__(self, path: Path) -> None:
        self._path = path

    def load(self) -> LedgerState:
        """The saved state; a missing or unreadable file starts empty (the unreadable one is
        reported)."""
        try:
            return LedgerState.from_dict(json.loads(self._path.read_text(encoding=ENCODING)))
        except FileNotFoundError:
            return LedgerState()
        except (OSError, ValueError, KeyError, TypeError) as error:
            log.warning("estado de metricas ilegible (%s); empiezo de cero", type(error).__name__)
            return LedgerState()

    def save(self, state: LedgerState) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        temp = self._path.with_suffix(".tmp")
        temp.write_text(json.dumps(state.to_dict()), encoding=ENCODING)
        temp.replace(self._path)


class DailyFileWriter:
    """Writes `daily-YYYY-MM-DD.json`; a day already on disk (an earlier run) is kept and the
    new file gets a `-runN` suffix, so a restart never overwrites it."""

    def __init__(self, directory: Path) -> None:
        self._directory = directory

    def write(self, day: date, report: Mapping[str, Any], *, partial: bool) -> None:
        self._directory.mkdir(parents=True, exist_ok=True)
        path = self._free_path(day)
        payload = {**report, "partial": partial}
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding=ENCODING)
        log.info("Reporte diario guardado en %s", path)

    def _free_path(self, day: date) -> Path:
        path = self._directory / f"daily-{day.isoformat()}.json"
        run = 1
        while path.exists():
            run += 1
            path = self._directory / f"daily-{day.isoformat()}-run{run}.json"
        return path

"""The alert journal: one JSON line per threat that appears or disappears."""

import logging
from collections.abc import Mapping
from datetime import datetime
from typing import Any, Protocol

from ogame_bot.defense.format import coords_text
from ogame_bot.defense.model import Threat

log = logging.getLogger(__name__)

EVENT_NEW = "threat_new"
EVENT_GONE = "threat_gone"


class RecordWriter(Protocol):
    """`JsonlWriter`: appends one record."""

    def write(self, record: Mapping[str, Any]) -> None:
        """Append `record`."""
        ...


class AlertJournal:
    """Writes `threat_new` / `threat_gone` records; a failing writer is logged, never raised."""

    def __init__(self, writer: RecordWriter) -> None:
        self._writer = writer

    def threat_new(self, threat: Threat, now: float) -> None:
        self._record(EVENT_NEW, threat, now)

    def threat_gone(self, threat: Threat, now: float) -> None:
        """`threat` is the last known state of the fleet that disappeared."""
        self._record(EVENT_GONE, threat, now)

    def _record(self, event: str, threat: Threat, now: float) -> None:
        record = {
            "ts": datetime.fromtimestamp(now).astimezone().isoformat(timespec="seconds"),
            "event": event,
            "fleet_id": threat.fleet_id,
            "kind": threat.kind.value,
            "origin": coords_text(threat.origin),
            "target": coords_text(threat.target),
            "seconds_to_impact": threat.seconds_to_impact,
            "ship_count": threat.ship_count,
        }
        try:
            self._writer.write(record)
        except (OSError, TypeError, ValueError) as error:
            log.error("No pude escribir el diario de alertas (%s)", type(error).__name__)

"""Holds the last snapshot and publishes one per tick (the bot's `TickPublisher`)."""

from ogame_bot.bot_loop import TickReport
from ogame_bot.debug_api.builder import SnapshotBuilder
from ogame_bot.debug_api.snapshot import Snapshot


class SnapshotStore:
    """The latest snapshot; replaced whole, never mutated."""

    def __init__(self) -> None:
        self.latest: Snapshot | None = None


class SnapshotPublisher:
    """Builds a snapshot from each tick report and stores it."""

    def __init__(self, builder: SnapshotBuilder, store: SnapshotStore) -> None:
        self._builder = builder
        self._store = store

    def publish(self, report: TickReport) -> None:
        """Replace the stored snapshot with one built from `report`."""
        self._store.latest = self._builder.build(report, self._store.latest)

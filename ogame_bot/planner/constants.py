"""Constants shared by the planner and the account."""

from ogame_bot.planner.specs import ResourceKind
from ogame_bot.planner.states import QueueKind

PLANET_QUEUES = (QueueKind.BUILDING, QueueKind.SHIPYARD)
"""The queues a planet owns; research is the account's."""

STORED_RESOURCES = (ResourceKind.METAL, ResourceKind.CRYSTAL, ResourceKind.DEUTERIUM)
"""The resources a storage building holds."""

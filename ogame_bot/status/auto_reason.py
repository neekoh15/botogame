"""Spanish reasons of the auto steps and of the caps that block a head. Pure text."""

from ogame_bot.planner.auto.contracts import (
    SECONDS_PER_MINUTE,
    AutoReason,
    AutoStep,
    CapReached,
)
from ogame_bot.status.names import NameOf


def _served(name: NameOf, item: str | None, level: int | None) -> str:
    if item is None:
        return ""
    return f"{name(item)} {level}" if level is not None else name(item)


def _economy_text(step: AutoStep, name: NameOf) -> str:
    text = f"adelantada: {_served(name, step.for_item, step.for_level)} espera recursos"
    if step.saved_seconds is not None and step.saved_seconds > 0:
        text += f"; ahorra ~{max(1, round(step.saved_seconds / SECONDS_PER_MINUTE))} min"
    return text


def auto_reason(step: AutoStep, name: NameOf) -> str:
    """Why the auto step exists, naming the item it serves when it has one."""
    if step.reason is AutoReason.STORAGE_FOR_COST:
        return f"necesario para {_served(name, step.for_item, step.for_level)}".rstrip()
    if step.reason is AutoReason.STORAGE_FILLING:
        return "almacen casi lleno"
    if step.reason is AutoReason.ECONOMY_PULL_FORWARD:
        return _economy_text(step, name)
    return "falta energia"


def cap_text(cap: CapReached, name: NameOf) -> str:
    """The head it blocks: the storage needed and the cap that forbids it."""
    return f"tope de {name(cap.storage_item)} alcanzado ({cap.needed_level} > {cap.cap})"

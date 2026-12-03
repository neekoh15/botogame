"""Pure decisions for the reload supervisor: exit codes, backoff, debounce, file diffs."""

from dataclasses import dataclass
from enum import Enum

EXIT_OK = 0
# Login expired / wrong universe / account not found / bad config / no universe data: retrying is useless.
EXIT_FATAL = 3
# Another bot holds the profile lock; the old one may still be shutting down, so retry.
EXIT_LOCKED = 4

BACKOFF_DELAYS_SECONDS = (10.0, 30.0, 60.0, 300.0)
STABLE_RUN_SECONDS = 300.0
DEBOUNCE_SECONDS = 3.0


class Action(Enum):
    RELAUNCH = "relaunch"
    STOP = "stop"


@dataclass(frozen=True)
class ExitDecision:
    action: Action
    message: str
    delay: float = 0.0
    exit_code: int = EXIT_OK


class Backoff:
    """Delay sequence for consecutive crashes; resets once a run lasted long enough."""

    def __init__(
        self, delays: tuple[float, ...] = BACKOFF_DELAYS_SECONDS, stable: float = STABLE_RUN_SECONDS
    ) -> None:
        self._delays = delays
        self._stable = stable
        self._attempt = 0

    def next_delay(self, ran_for: float) -> float:
        if ran_for >= self._stable:
            self._attempt = 0
        delay = self._delays[min(self._attempt, len(self._delays) - 1)]
        self._attempt += 1
        return delay

    def reset(self) -> None:
        self._attempt = 0


def decide_on_exit(code: int, ran_for: float, backoff: Backoff) -> ExitDecision:
    """What the supervisor does when the child exits by itself (not because of a reload)."""
    if code == EXIT_OK:
        return ExitDecision(Action.STOP, "El bot termino con normalidad: detengo el supervisor")
    if code == EXIT_FATAL:
        return ExitDecision(
            Action.STOP,
            "Error fatal (login vencido, universo/cuenta/config incorrectos o sin datos del "
            "universo; ver el ultimo ERROR del bot): detengo el supervisor",
            exit_code=EXIT_FATAL,
        )
    delay = backoff.next_delay(ran_for)
    reason = "El perfil esta en uso" if code == EXIT_LOCKED else f"El bot se cayo (codigo {code})"
    return ExitDecision(Action.RELAUNCH, f"{reason}, relanzando en {delay:g} s", delay)


class Debouncer:
    """Fires once after changes stop for `quiet` seconds, however many changes came."""

    def __init__(self, quiet: float = DEBOUNCE_SECONDS) -> None:
        self._quiet = quiet
        self._last_change: float | None = None

    def note_change(self, now: float) -> None:
        self._last_change = now

    def fire_if_quiet(self, now: float) -> bool:
        if self._last_change is None or now - self._last_change < self._quiet:
            return False
        self._last_change = None
        return True

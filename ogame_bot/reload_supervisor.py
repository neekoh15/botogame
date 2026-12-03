"""Supervisor loop: runs the bot as a child, restarts it on code changes and after crashes."""

import logging
from collections.abc import Callable
from typing import Protocol

from ogame_bot.reload_policy import Action, Backoff, Debouncer, decide_on_exit

log = logging.getLogger("ogame_bot.reload")

POLL_SECONDS = 2.0
GRACEFUL_STOP_TIMEOUT_SECONDS = 30.0
STOP_CHECK_SECONDS = 0.2


class ChildProcess(Protocol):
    def poll(self) -> int | None: ...
    def request_stop(self) -> None: ...
    def kill(self) -> None: ...


class ReloadSupervisor:
    def __init__(
        self,
        launch: Callable[[], ChildProcess],
        detect_change: Callable[[], bool],
        clock: Callable[[], float],
        sleep: Callable[[float], None],
        debouncer: Debouncer | None = None,
    ) -> None:
        self._launch = launch
        self._detect_change = detect_change
        self._clock = clock
        self._sleep = sleep
        self._debouncer = debouncer or Debouncer()
        self._backoff = Backoff()
        self._child: ChildProcess | None = None

    def run(self) -> int:
        """Supervise until a stop decision; returns the process exit code."""
        try:
            return self._loop()
        except KeyboardInterrupt:
            log.info("Detenido por el usuario: cierro el bot")
            self._stop_child()
            return 0

    def _loop(self) -> int:
        while True:
            started = self._clock()
            code = self._run_one_child()
            if code is None:  # reload: relaunch right away
                self._backoff.reset()
                continue
            decision = decide_on_exit(code, self._clock() - started, self._backoff)
            log.info("%s", decision.message)
            if decision.action is Action.STOP:
                return decision.exit_code
            self._wait_before_relaunch(decision.delay)

    def _run_one_child(self) -> int | None:
        """Run a child until it exits (its code) or a reload stops it (None)."""
        child = self._child = self._launch()
        while True:
            self._sleep(POLL_SECONDS)
            code = child.poll()
            if code is not None:
                return code
            if self._change_due():
                log.info("Cambios detectados, reiniciando el bot")
                self._stop_child()
                return None

    def _wait_before_relaunch(self, delay: float) -> None:
        """Wait out the backoff; a settled code change cuts it short."""
        deadline = self._clock() + delay
        while self._clock() < deadline:
            self._sleep(min(POLL_SECONDS, max(deadline - self._clock(), 0.0)))
            if self._change_due():
                log.info("Cambios detectados, relanzando sin esperar")
                return

    def _change_due(self) -> bool:
        now = self._clock()
        if self._detect_change():
            self._debouncer.note_change(now)
        return self._debouncer.fire_if_quiet(now)

    def _stop_child(self) -> None:
        """Ask the child to close the session itself; kill it only after the timeout."""
        child = self._child
        if child is None or child.poll() is not None:
            return
        child.request_stop()
        deadline = self._clock() + GRACEFUL_STOP_TIMEOUT_SECONDS
        while self._clock() < deadline:
            if child.poll() is not None:
                return
            self._sleep(STOP_CHECK_SECONDS)
        log.warning("El bot no cerro en %g s: lo mato a la fuerza", GRACEFUL_STOP_TIMEOUT_SECONDS)
        child.kill()

"""Evita que Windows suspenda el sistema por inactividad mientras el bot corre."""

import ctypes
import logging
import sys
from collections.abc import Callable, Iterator
from contextlib import contextmanager

log = logging.getLogger(__name__)

ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001

SetExecutionState = Callable[[int], int]


def _kernel32_set_state() -> SetExecutionState:
    return ctypes.windll.kernel32.SetThreadExecutionState  # type: ignore[attr-defined,no-any-return]


@contextmanager
def keep_awake(
    set_state: SetExecutionState | None = None, platform: str = sys.platform
) -> Iterator[None]:
    """SetThreadExecutionState es por hilo: entrar y salir desde el mismo hilo."""
    if set_state is None:
        if platform != "win32":
            yield
            return
        set_state = _kernel32_set_state()
    if set_state(ES_CONTINUOUS | ES_SYSTEM_REQUIRED) == 0:
        log.warning("No se pudo bloquear la suspension por inactividad")
    else:
        log.info(
            "Suspension por inactividad bloqueada mientras el bot corre "
            "(la pantalla puede apagarse)"
        )
    try:
        yield
    finally:
        set_state(ES_CONTINUOUS)

"""Runs uvicorn inside the bot's event loop, bound to 127.0.0.1, until cancelled."""

import asyncio
import contextlib
import logging
import socket
import sys

from fastapi import FastAPI

log = logging.getLogger(__name__)

HOST = "127.0.0.1"
STOP_TIMEOUT_SECONDS = 5.0


def _bind(port: int) -> socket.socket:
    """A listening socket on loopback; OSError when the port is taken."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        if sys.platform != "win32":  # on Windows it would let a second process steal the port
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((HOST, port))
        sock.listen(16)
    except OSError:
        sock.close()
        raise
    sock.setblocking(False)
    return sock


async def serve_api(app: FastAPI, port: int) -> None:
    """Serve `app` until cancelled; a taken port only logs a warning. On cancel the server
    stops gracefully and the port is freed. The bot keeps its own signal handling."""
    import uvicorn

    try:
        sock = _bind(port)
    except OSError as error:
        log.warning("API de debug deshabilitada: puerto %d ocupado (%s)", port, error.strerror)
        return
    server = uvicorn.Server(uvicorn.Config(app, log_level="warning"))
    server.capture_signals = contextlib.nullcontext  # type: ignore[method-assign]
    task = asyncio.create_task(server.serve([sock]))
    log.info("API de debug en http://%s:%d/docs", HOST, port)
    try:
        await asyncio.shield(task)
    except asyncio.CancelledError:
        server.should_exit = True
        with contextlib.suppress(asyncio.TimeoutError, asyncio.CancelledError):
            await asyncio.wait_for(task, STOP_TIMEOUT_SECONDS)
        raise
    except (Exception, SystemExit) as error:  # uvicorn exits with SystemExit on a failed startup
        log.warning("API de debug detenida (%s): %s", type(error).__name__, str(error)[:200])
    finally:
        sock.close()

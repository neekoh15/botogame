"""The server binds loopback only, survives a busy port and frees the port on cancel."""

import asyncio
import socket

import httpx
from fastapi import FastAPI

from ogame_bot.debug_api.server import HOST, serve_api


def _app() -> FastAPI:
    app = FastAPI()

    @app.get("/ping")
    def ping() -> dict[str, bool]:
        return {"ok": True}

    return app


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind((HOST, 0))
        return sock.getsockname()[1]


async def _wait_until_up(port: int) -> None:
    async with httpx.AsyncClient() as client:
        for _ in range(100):
            try:
                await client.get(f"http://{HOST}:{port}/ping")
                return
            except httpx.TransportError:
                await asyncio.sleep(0.05)
    raise AssertionError("server did not come up")


def test_serves_on_loopback_and_frees_the_port_when_cancelled():
    port = _free_port()

    async def scenario() -> None:
        task = asyncio.create_task(serve_api(_app(), port))
        await _wait_until_up(port)
        async with httpx.AsyncClient() as client:
            assert (await client.get(f"http://{HOST}:{port}/ping")).json() == {"ok": True}
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)

    asyncio.run(scenario())
    with socket.socket() as sock:  # the port is free again
        sock.bind((HOST, port))


def test_a_busy_port_returns_without_serving():
    with socket.socket() as taken:
        taken.bind((HOST, 0))
        taken.listen(1)
        port = taken.getsockname()[1]
        asyncio.run(asyncio.wait_for(serve_api(_app(), port), timeout=5))


def test_a_server_that_dies_on_its_own_does_not_raise(monkeypatch):
    import uvicorn

    async def dies(self, sockets=None):
        raise RuntimeError("boom")

    monkeypatch.setattr(uvicorn.Server, "serve", dies)
    asyncio.run(asyncio.wait_for(serve_api(_app(), _free_port()), timeout=5))

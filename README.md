# OGame bot

Drives your real Chrome through a persistent Playwright profile. The bot never handles
Gameforge credentials: you log in by hand once and the profile keeps the session cookie.

## Setup

```
uv sync
copy .env.example .env      # adjust if needed
```

1. Create the profile (Chrome opens on the lobby; log in, then close the window):
   `uv run python -m scripts.init_profile`
2. Start the bot:
   `uv run python -m ogame_bot`

To leave it running unattended, add `--reload`: a supervisor restarts the bot (gracefully, so
Chrome releases the profile) when `ogame_bot/**/*.py` or `paths/**/*.toml` change, and relaunches
it with a backoff if it crashes. Ctrl+C stops the bot and the supervisor.
`uv run python -m ogame_bot --reload`

If the session drops and the token is gone, the bot stops and asks you to repeat step 1.

## Development

`uv run pytest -q` and `uv run ruff check .`

## Debug API (read-only)

While the bot runs it serves what it knew after its last tick on `127.0.0.1:8765` (`OGAME_DEBUG_API_PORT`, `0` disables it). It never calls the game and only answers GET:

```
curl 127.0.0.1:8765/health
curl 127.0.0.1:8765/state
curl 127.0.0.1:8765/plan
curl "127.0.0.1:8765/logs?n=200"      # max 2000
curl 127.0.0.1:8765/metrics/today
```

Interactive docs at `http://127.0.0.1:8765/docs`. Before the first tick `/state`, `/plan` and `/metrics/today` answer 503. If the port is busy, or fastapi/uvicorn are missing, the bot logs a warning and runs without the API.

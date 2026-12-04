import asyncio

from ogame_bot.game.contracts import FleetStatus, GameError
from ogame_bot.status.movement_capture import (
    EVENTLIST_FILE,
    MOVEMENT_FILE,
    RETRY_SECONDS,
    MovementCapture,
    sanitize_capture,
)
from tests.fakes import GET_HTML, GET_JSON, FakeGameClient

IN_FLIGHT = FleetStatus(2, 4, 1, 3, {})
IDLE = FleetStatus(0, 4, 0, 3, {})
PAGE = '<div id="movements"><span class="fleet">row</span></div>'


def _client(movement=PAGE) -> FakeGameClient:
    eventlist = {"content": {"eventlist": "<table id='eventContent'></table>"}, "serverTime": 1}
    return (
        FakeGameClient()
        .script(GET_HTML, "movement", None, movement)
        .script(GET_JSON, "eventlist", "catchEvents", eventlist)
    )


class _Clock:
    now = 0.0

    def __call__(self) -> float:
        return self.now


def _run(capture: MovementCapture, status: FleetStatus) -> None:
    asyncio.run(capture.maybe_capture(status))


def test_writes_both_files_only_when_fleets_are_in_flight(tmp_path) -> None:
    client = _client()
    capture = MovementCapture(client, tmp_path)
    _run(capture, IDLE)
    assert client.calls == [] and not list(tmp_path.iterdir())
    _run(capture, IN_FLIGHT)
    assert "row" in (tmp_path / MOVEMENT_FILE).read_text(encoding="utf-8")
    assert (tmp_path / EVENTLIST_FILE).exists()


def test_no_request_once_captured(tmp_path) -> None:
    client = _client()
    capture = MovementCapture(client, tmp_path)
    _run(capture, IN_FLIGHT)
    calls = len(client.calls)
    _run(capture, IN_FLIGHT)
    _run(MovementCapture(client, tmp_path), IN_FLIGHT)  # a restart finds the files
    assert len(client.calls) == calls


def test_failure_does_not_raise_and_retries_after_the_wait(tmp_path) -> None:
    client = _client(GameError("boom"))
    client._scripts[(GET_HTML, "movement", None)].append(PAGE)  # the second read works
    clock = _Clock()
    capture = MovementCapture(client, tmp_path, clock)
    _run(capture, IN_FLIGHT)
    assert not list(tmp_path.iterdir())
    _run(capture, IN_FLIGHT)
    assert len(client.calls) == 1  # still waiting
    clock.now = RETRY_SECONDS + 1
    _run(capture, IN_FLIGHT)
    assert (tmp_path / MOVEMENT_FILE).exists()


def test_sanitizer_removes_tokens_and_session_ids() -> None:
    html = (
        '<input type="hidden" name="token" value="abcdef1234567890">'
        "<script>var token = 'abcdef1234567890';</script>"
        '<a href="?page=x&token=abcdef1234567890">go</a>'
        '<input name="newAjaxToken" value="zzzzzzzz9999">'
        "<p>PHPSESSID=abcdef1234567890 keep me</p>"
        '<span data-json=\'{"newAjaxToken":"abcdef1234567890"}\'>k</span>'
    )
    clean = sanitize_capture(html)
    assert "abcdef1234567890" not in clean and "zzzzzzzz9999" not in clean
    assert "keep me" in clean and ">go<" in clean

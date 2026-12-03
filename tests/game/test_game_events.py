import asyncio
import logging
from pathlib import Path

import pytest

from ogame_bot.game.contracts import Coords, CoordsKind, GameError, Mission
from ogame_bot.game.events import get_event_snapshot, sanitize_event_html
from tests.fakes import FakeGameClient

FIXTURES = Path(__file__).parent.parent / "fixtures" / "state"
SERVER_TIME = 1796250000


def _client(html: str | None = None) -> FakeGameClient:
    if html is None:
        html = (FIXTURES / "event_list_rows.html").read_text(encoding="utf-8")
    reply = {"content": {"eventlist": html}, "serverTime": SERVER_TIME}
    return FakeGameClient().script("get_json", "eventlist", "catchEvents", reply)


def _snapshot(client: FakeGameClient | None = None):
    return asyncio.run(get_event_snapshot(client or _client()))


def _by_id() -> dict:
    return {e.fleet_id: e for e in _snapshot().events}


def test_snapshot_carries_the_server_time_of_the_response():
    assert _snapshot().server_time == SERVER_TIME


@pytest.mark.parametrize(
    "reply", [{"content": {"eventlist": "<table></table>"}}, {"serverTime": 1}]
)
def test_response_without_server_time_or_list_raises(reply):
    client = FakeGameClient().script("get_json", "eventlist", "catchEvents", reply)
    with pytest.raises(GameError):
        asyncio.run(get_event_snapshot(client))


def test_target_kind_comes_from_the_markup():
    by_id = _by_id()
    assert by_id[101].target == Coords(1, 100, 5, CoordsKind.MOON)
    assert by_id[101].origin == Coords(2, 50, 3, CoordsKind.PLANET)
    assert by_id[103].target == Coords(1, 100, 9, CoordsKind.DEBRIS)
    assert by_id[102].target == Coords(1, 100, 5, CoordsKind.PLANET)


def test_row_fields_hostile_return_ships_and_arrival():
    by_id = _by_id()
    assert by_id[101].hostile
    assert by_id[101].arrival == 1796250600
    assert by_id[101].ship_count == 1250
    assert by_id[101].mission is Mission.ATTACK
    assert not by_id[103].hostile
    assert by_id[103].ship_count is None
    assert by_id[104].is_return


def test_acs_row_is_a_union_attack():
    assert _by_id()[102].mission is Mission.UNION_ATTACK


def test_unknown_mission_keeps_the_row_with_no_mission():
    assert _by_id()[104].mission is None


def test_unreadable_rows_are_counted_and_logged_once(caplog):
    with caplog.at_level(logging.WARNING):
        snapshot = _snapshot()
    assert [e.fleet_id for e in snapshot.events] == [101, 102, 103, 104]
    assert snapshot.skipped == 2
    assert len([r for r in caplog.records if r.levelno == logging.WARNING]) == 1
    assert "<tr" not in caplog.text


def test_clean_snapshot_does_not_warn(caplog):
    with caplog.at_level(logging.WARNING):
        snapshot = _snapshot(_client('<table id="eventContent"><tbody></tbody></table>'))
    assert snapshot.events == ()
    assert snapshot.skipped == 0
    assert caplog.records == []


def test_sanitized_html_has_no_script_and_no_token_value():
    html = (
        '<div><script>var token = "abcdef0123456789";</script>'
        '<input type="hidden" name="token" value="abcdef0123456789">'
        '<input value="abcdef0123456789" name="newAjaxToken">'
        '<a href="?page=x&token=abcdef0123456789">go</a><p>keep me</p></div>'
    )
    clean = sanitize_event_html(html)
    assert "<script" not in clean
    assert "abcdef0123456789" not in clean
    assert "keep me" in clean

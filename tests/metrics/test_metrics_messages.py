"""Expedition reports: parsing a messages list tolerantly, and reading it through the client."""

import asyncio

import pytest

from ogame_bot.game.messages import (
    ExpeditionOutcome,
    MessageParseError,
    get_expedition_reports,
    parse_expedition_reports,
)
from tests.fakes import POST_ACTION, FakeGameClient

# Hand-written, NOT captured live: the real markup is unverified.
LIST = """
<ul class="messages">
  <li class="msg" data-msg-id="101">
    <div class="msg_head"><span class="msg_title">Expedition Result</span>
      <span class="msg_date">03.12.2026 10:15:02</span></div>
    <div class="msg_content">Your fleet found 12.500 Metal and 3,200 Crystal.<br/>Nice.</div>
  </li>
  <li class="msg" data-msg-id="102">
    <span class="msg_date">03.12.2026 11:15:02</span>
    <div class="msg_content">The crew saw something strange and wrote it down.</div>
  </li>
  <li class="msg" data-msg-id="103">
    <div class="msg_content">A black hole swallowed the fleet. Contact was lost.</div>
  </li>
  <li class="msg" data-msg-id="104">
    <div class="msg_content">The expedition found 120 Dark Matter.</div>
  </li>
  <li class="msg"><div class="msg_content">No id on this one, 5 Metal</div></li>
</ul>
"""


def _by_id(markup):
    parsed = parse_expedition_reports(markup)
    return parsed, {r.report_id: r for r in parsed.reports}


def test_resource_report_yields_outcome_amounts_and_date():
    _, reports = _by_id(LIST)
    report = reports["101"]
    assert report.outcome is ExpeditionOutcome.RESOURCES
    assert (report.metal, report.crystal, report.deuterium) == (12500, 3200, 0)
    assert report.resources_found == 15700
    assert report.reported_at == "03.12.2026 10:15:02"


def test_other_outcomes_and_unknown_text():
    parsed, reports = _by_id(LIST)
    assert reports["102"].outcome is ExpeditionOutcome.OTHER
    assert reports["103"].outcome is ExpeditionOutcome.LOSS
    assert reports["104"].outcome is ExpeditionOutcome.DARK_MATTER
    assert reports["104"].dark_matter == 120
    assert reports["102"].reported_at == "03.12.2026 11:15:02"


def test_item_without_id_is_skipped_and_counted():
    parsed, reports = _by_id(LIST)
    assert parsed.skipped == 1
    assert len(reports) == 4


def test_unclosed_and_garbled_markup_does_not_raise():
    parsed = parse_expedition_reports('<li class="msg" data-msg-id="7"><b>found 5 Metal <i>')
    assert parsed.reports == ()  # never closed: nothing is invented
    assert parse_expedition_reports("").reports == ()


def test_reader_posts_the_expedition_tab_and_parses_the_reply():
    client = FakeGameClient().script(POST_ACTION, "messages", "getMessagesList", {"html": LIST})
    parsed = asyncio.run(get_expedition_reports(client, planet_id=9))
    assert len(parsed.reports) == 4
    call = client.calls_to(POST_ACTION, "messages")[0]
    assert call.data["activeSubTab"] == 22
    assert call.planet_id == 9


def test_reply_without_text_is_a_parse_error():
    client = FakeGameClient().script(POST_ACTION, "messages", "getMessagesList", {"status": 1})
    with pytest.raises(MessageParseError):
        asyncio.run(get_expedition_reports(client))

"""Expedition reports, read from the game's messages list (read-only).

`parse_expedition_reports` is pure and tolerant: the markup and the English wording are NOT
verified live, so anything it cannot place is an `OTHER` outcome and an item without an id is
skipped and counted. `get_expedition_reports` fetches through the injected client.
"""

import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from html.parser import HTMLParser
from typing import Any

from ogame_bot.game import endpoints
from ogame_bot.game._calls import post_endpoint
from ogame_bot.game.contracts import GameClient, GameError

MESSAGE_ID_ATTRIBUTE = "data-msg-id"
DATE_CLASS = "msg_date"
FIRST_PAGE = 1

_AMOUNT_RE = re.compile(r"(\d[\d.,]*)\s*(metal|crystal|deuterium|dark matter)", re.IGNORECASE)
_LOSS_WORDS = ("lost", "destroyed", "black hole", "never return", "vanished", "no more contact")
_SHIP_WORDS = ("joined your fleet", "joined the fleet", "ships have", "additional ships")
_NOTHING_WORDS = ("nothing", "empty", "boring", "uneventful")


class MessageParseError(GameError):
    """The messages reply has no readable markup at all."""


class ExpeditionOutcome(StrEnum):
    """What an expedition found."""

    RESOURCES = "resources"
    SHIPS = "ships"
    DARK_MATTER = "dark_matter"
    NOTHING = "nothing"
    LOSS = "loss"
    OTHER = "other"


@dataclass(frozen=True)
class ExpeditionReport:
    """One expedition report. `reported_at` is the game's date text, kept as shown."""

    report_id: str
    outcome: ExpeditionOutcome
    metal: int = 0
    crystal: int = 0
    deuterium: int = 0
    dark_matter: int = 0
    reported_at: str = ""

    @property
    def resources_found(self) -> int:
        """Metal, crystal and deuterium together (what the cargo holds)."""
        return self.metal + self.crystal + self.deuterium


@dataclass(frozen=True)
class ParsedMessages:
    """Reports found, and how many message items had no id and were skipped."""

    reports: tuple[ExpeditionReport, ...]
    skipped: int = 0


@dataclass
class _Span:
    """An element being followed: `depth` counts open tags of its own name."""

    tag: str
    depth: int = 1

    def opens(self, tag: str) -> None:
        if tag == self.tag:
            self.depth += 1

    def closes(self, tag: str) -> bool:
        """True when `tag` closes the element itself."""
        if tag != self.tag:
            return False
        self.depth -= 1
        return self.depth == 0


@dataclass
class _Item:
    report_id: str
    span: _Span
    date_span: _Span | None = None
    text: list[str] = field(default_factory=list)
    date: list[str] = field(default_factory=list)


class _ItemCollector(HTMLParser):
    """Collects the text of every element carrying `data-msg-id`, and counts message-like items
    with no id."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.items: list[_Item] = []
        self.skipped = 0
        self._open: _Item | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = dict(attrs)
        classes = (values.get("class") or "").split()
        item = self._open
        if item is None:
            report_id = (values.get(MESSAGE_ID_ATTRIBUTE) or "").strip()
            if report_id:
                self._open = _Item(report_id, _Span(tag))
            elif "msg" in classes:
                self.skipped += 1
            return
        item.span.opens(tag)
        if item.date_span is not None:
            item.date_span.opens(tag)
        elif DATE_CLASS in classes:
            item.date_span = _Span(tag)

    def handle_endtag(self, tag: str) -> None:
        item = self._open
        if item is None:
            return
        if item.date_span is not None and item.date_span.closes(tag):
            item.date_span = None
        if item.span.closes(tag):
            self.items.append(item)
            self._open = None

    def handle_data(self, data: str) -> None:
        item = self._open
        if item is None:
            return
        item.text.append(data)
        if item.date_span is not None:
            item.date.append(data)


def _number(raw: str) -> int:
    digits = re.sub(r"\D", "", raw)
    return int(digits) if digits else 0


def _amounts(text: str) -> dict[str, int]:
    found: dict[str, int] = {}
    for amount, name in _AMOUNT_RE.findall(text):
        key = name.lower().replace(" ", "_")
        found[key] = found.get(key, 0) + _number(amount)
    return found


def _outcome(text: str, found: Mapping[str, int]) -> ExpeditionOutcome:
    lowered = text.lower()
    if found.get("dark_matter", 0) > 0:
        return ExpeditionOutcome.DARK_MATTER
    if any(found.get(name, 0) > 0 for name in ("metal", "crystal", "deuterium")):
        return ExpeditionOutcome.RESOURCES
    for words, outcome in (
        (_LOSS_WORDS, ExpeditionOutcome.LOSS),
        (_SHIP_WORDS, ExpeditionOutcome.SHIPS),
        (_NOTHING_WORDS, ExpeditionOutcome.NOTHING),
    ):
        if any(word in lowered for word in words):
            return outcome
    return ExpeditionOutcome.OTHER


def _report_of(item: _Item) -> ExpeditionReport:
    text = " ".join(" ".join(item.text).split())
    found = _amounts(text)
    return ExpeditionReport(
        report_id=item.report_id,
        outcome=_outcome(text, found),
        metal=found.get("metal", 0),
        crystal=found.get("crystal", 0),
        deuterium=found.get("deuterium", 0),
        dark_matter=found.get("dark_matter", 0),
        reported_at=" ".join(" ".join(item.date).split()),
    )


def parse_expedition_reports(markup: str) -> ParsedMessages:
    """The reports in a messages list markup; no items at all is an empty result, not an error."""
    collector = _ItemCollector()
    collector.feed(markup)
    collector.close()
    return ParsedMessages(tuple(_report_of(item) for item in collector.items), collector.skipped)


def _strings(value: Any) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, Mapping):
        for inner in value.values():
            yield from _strings(inner)
    elif isinstance(value, list):
        for inner in value:
            yield from _strings(inner)


async def get_expedition_reports(
    client: GameClient, *, planet_id: int | None = None
) -> ParsedMessages:
    """The first page of the expedition messages; `MessageParseError` when the reply holds no
    text to read (the reply shape is unverified live)."""
    form = {
        endpoints.FIELD_ACTIVE_SUB_TAB: endpoints.SUB_TAB_EXPEDITIONS,
        endpoints.FIELD_SHOW_TRASH: 0,
        endpoints.FIELD_MESSAGE_PAGE: FIRST_PAGE,
    }
    reply = await post_endpoint(client, endpoints.GET_MESSAGES_LIST, form, planet_id=planet_id)
    markup = "\n".join(_strings(reply))
    if not markup.strip():
        raise MessageParseError("messages reply without markup")
    return parse_expedition_reports(markup)


class ExpeditionReportReader:
    """Reads the expedition reports through `client`, for one planet."""

    def __init__(self, client: GameClient, planet_id: int | None = None) -> None:
        self._client = client
        self._planet_id = planet_id

    async def fetch(self) -> ParsedMessages:
        return await get_expedition_reports(self._client, planet_id=self._planet_id)

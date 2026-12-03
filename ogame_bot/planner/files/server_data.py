"""Reads the universe's `serverData.xml` (as served by the game) into `UniverseParams`."""

import xml.etree.ElementTree as ET
from pathlib import Path as FsPath

from ogame_bot.planner.errors import DataFileError
from ogame_bot.planner.specs import UniverseParams

TAG_SPEED = "speed"
TAG_RESEARCH_DIVISOR = "researchDurationDivisor"
TAG_EXPLORER_RESEARCH = "explorerBonusIncreasedResearchSpeed"
TAG_EXPLORER_EXPEDITION = "explorerBonusIncreasedExpeditionOutcome"


def _number(root: ET.Element, tag: str) -> float | None:
    """The numeric text of `<tag>`; None when absent or empty; DataFileError when not a number."""
    node = root.find(tag)
    text = (node.text or "").strip() if node is not None else ""
    if not text:
        return None
    try:
        return float(text)
    except ValueError as error:
        raise DataFileError(f"serverData.xml: <{tag}> is not a number: {text!r}") from error


def parse_server_data(xml_text: str) -> UniverseParams:
    """Universe parameters from `serverData.xml` text.

    `economy_speed` = `<speed>`; `research_speed` = `<speed>` times `<researchDurationDivisor>`
    (8 x 2 = 16 on s279-en); `explorer_research_bonus` and `explorer_expedition_bonus` from
    `<explorerBonusIncreasedResearchSpeed>` / `<explorerBonusIncreasedExpeditionOutcome>` when
    present, else the `UniverseParams` defaults. The bonuses are factors, as the game serves
    them (0.25 = +25%), the same unit `UniverseParams` uses. DataFileError on invalid XML or a
    missing or non-numeric `<speed>`.
    """
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as error:
        raise DataFileError(f"serverData.xml is not valid XML: {error}") from error
    speed = _number(root, TAG_SPEED)
    if speed is None:
        raise DataFileError("serverData.xml has no <speed>")
    defaults = UniverseParams()
    divisor = _number(root, TAG_RESEARCH_DIVISOR) or 1.0
    research_bonus = _number(root, TAG_EXPLORER_RESEARCH)
    expedition_bonus = _number(root, TAG_EXPLORER_EXPEDITION)
    if research_bonus is None:
        research_bonus = defaults.explorer_research_bonus
    if expedition_bonus is None:
        expedition_bonus = defaults.explorer_expedition_bonus
    try:
        return UniverseParams(speed, speed * divisor, research_bonus, expedition_bonus)
    except ValueError as error:
        raise DataFileError(f"serverData.xml has invalid speeds: {error}") from error


def load_server_data(file: FsPath) -> UniverseParams:
    """`parse_server_data` of the file's text; DataFileError if the file cannot be read."""
    try:
        text = file.read_text(encoding="utf-8")
    except OSError as error:
        raise DataFileError(f"cannot read {file}: {error}") from error
    return parse_server_data(text)

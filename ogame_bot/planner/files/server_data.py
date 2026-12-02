"""Reads the universe's `serverData.xml` (as served by the game) into `UniverseParams`."""

from pathlib import Path as FsPath

from ogame_bot.planner.specs import UniverseParams


def parse_server_data(xml_text: str) -> UniverseParams:
    """Universe parameters from `serverData.xml` text.

    `economy_speed` = `<speed>`; `research_speed` = `<speed>` times `<researchDurationDivisor>`
    (8 x 2 = 16 on s279-en); `explorer_research_bonus` and `explorer_expedition_bonus` from
    `<explorerBonusIncreasedResearchSpeed>` / `<explorerBonusIncreasedExpeditionOutcome>` when
    present, else the `UniverseParams` defaults. DataFileError on invalid XML or a missing or
    non-numeric `<speed>`.
    """
    raise NotImplementedError


def load_server_data(file: FsPath) -> UniverseParams:
    """`parse_server_data` of the file's text; DataFileError if the file cannot be read."""
    raise NotImplementedError

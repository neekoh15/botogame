"""Universe speeds: parsing serverData.xml and the fetch-then-cache fallback at startup."""

import http.client

import pytest

from ogame_bot.planner.errors import DataFileError
from ogame_bot.planner.files.server_data import load_server_data, parse_server_data
from ogame_bot.universe_params import resolve_universe_params

SAMPLE = (
    "<serverData><speed>8</speed><researchDurationDivisor>2</researchDurationDivisor>"
    "<explorerBonusIncreasedResearchSpeed>0.3</explorerBonusIncreasedResearchSpeed>"
    "<explorerBonusIncreasedExpeditionOutcome>0.6</explorerBonusIncreasedExpeditionOutcome>"
    "</serverData>"
)


def test_parse_gives_both_speeds_and_the_explorer_bonuses():
    params = parse_server_data(SAMPLE)
    assert (params.economy_speed, params.research_speed) == (8.0, 16.0)
    assert (params.explorer_research_bonus, params.explorer_expedition_bonus) == (0.3, 0.6)


def test_parse_defaults_when_divisor_and_bonuses_are_absent():
    params = parse_server_data("<serverData><speed>3</speed></serverData>")
    assert (params.economy_speed, params.research_speed) == (3.0, 3.0)


@pytest.mark.parametrize(
    "text",
    ["<serverData>", "<serverData></serverData>", "<serverData><speed>fast</speed></serverData>"],
)
def test_parse_rejects_invalid_xml_and_missing_or_bad_speed(text):
    with pytest.raises(DataFileError):
        parse_server_data(text)


def test_load_missing_file_is_a_data_file_error(tmp_path):
    with pytest.raises(DataFileError):
        load_server_data(tmp_path / "nope.xml")


def _failing(host):
    raise OSError("network down")


def test_successful_fetch_is_cached(tmp_path):
    cache = tmp_path / "s1" / "serverData.xml"
    params = resolve_universe_params("h", cache, lambda host: SAMPLE)
    assert params.economy_speed == 8.0
    assert cache.read_text(encoding="utf-8") == SAMPLE


def test_failed_fetch_uses_the_cached_file(tmp_path):
    cache = tmp_path / "serverData.xml"
    cache.write_text(SAMPLE, encoding="utf-8")
    assert resolve_universe_params("h", cache, _failing).research_speed == 16.0


def test_garbage_fetch_does_not_overwrite_a_good_cache(tmp_path):
    cache = tmp_path / "serverData.xml"
    cache.write_text(SAMPLE, encoding="utf-8")
    assert resolve_universe_params("h", cache, lambda host: "<html>").economy_speed == 8.0
    assert cache.read_text(encoding="utf-8") == SAMPLE


def test_no_fetch_and_no_cache_is_fatal_not_speed_one(tmp_path):
    with pytest.raises(DataFileError):
        resolve_universe_params("h", tmp_path / "serverData.xml", _failing)


def test_http_exception_falls_back_to_the_cache(tmp_path):
    def broken(host):
        raise http.client.IncompleteRead(b"<serv")

    cache = tmp_path / "serverData.xml"
    cache.write_text(SAMPLE, encoding="utf-8")
    assert resolve_universe_params("h", cache, broken).economy_speed == 8.0


def test_cache_write_failure_still_returns_the_fetched_params(tmp_path):
    blocker = tmp_path / "s1"
    blocker.write_text("a file where the cache directory should be", encoding="utf-8")
    params = resolve_universe_params("h", blocker / "serverData.xml", lambda host: SAMPLE)
    assert params.economy_speed == 8.0

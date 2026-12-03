import logging

from ogame_bot.defense.model import Threat, ThreatKind
from ogame_bot.game.contracts import Coords
from ogame_bot.metrics.alerts import AlertJournal

NOW = 1_700_000_000.0
THREAT = Threat(7, ThreatKind.ATTACK, Coords(9, 9, 9), Coords(1, 2, 3), 1100, 1000, 100.0, 5)


class Writer:
    def __init__(self, fail=False) -> None:
        self.records: list[dict] = []
        self.fail = fail

    def write(self, record) -> None:
        if self.fail:
            raise OSError("disk full")
        self.records.append(dict(record))


def test_records_carry_the_agreed_fields():
    writer = Writer()
    journal = AlertJournal(writer)
    journal.threat_new(THREAT, NOW)
    journal.threat_gone(THREAT, NOW)
    new, gone = writer.records
    assert [new["event"], gone["event"]] == ["threat_new", "threat_gone"]
    assert {k: new[k] for k in new if k not in ("ts", "event")} == {
        "fleet_id": 7,
        "kind": "attack",
        "origin": "9:9:9",
        "target": "1:2:3",
        "seconds_to_impact": 100.0,
        "ship_count": 5,
    }
    assert "ts" in new


def test_writer_failure_is_logged_not_raised(caplog):
    with caplog.at_level(logging.ERROR):
        AlertJournal(Writer(fail=True)).threat_new(THREAT, NOW)
    errors = [r for r in caplog.records if r.levelno == logging.ERROR]
    assert [r.name for r in errors] == ["ogame_bot.metrics.alerts"]

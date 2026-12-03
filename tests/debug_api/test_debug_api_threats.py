"""/state lists the current threats, with server-relative seconds to impact."""

from fastapi.testclient import TestClient

from ogame_bot.bot_loop import TickReport
from ogame_bot.debug_api.app import ApiInfo, create_app
from ogame_bot.debug_api.builder import SnapshotBuilder
from ogame_bot.debug_api.store import SnapshotPublisher, SnapshotStore
from ogame_bot.defense.model import Threat, ThreatKind
from ogame_bot.domain.path_runner import TickResult
from ogame_bot.game.contracts import Coords

NOW = 1_700_000_000.0
THREAT = Threat(
    7, ThreatKind.ATTACK, Coords(9, 9, 9), Coords(1, 2, 3), 5_001_000, 5_000_000, 1000.0, 5
)


class _Account:
    planets: dict = {}
    research: dict = {}


def test_state_exposes_threats(tmp_path):
    store = SnapshotStore()
    threats = [THREAT]
    builder = SnapshotBuilder(_Account(), lambda: None, lambda: None, lambda: threats)
    SnapshotPublisher(builder, store).publish(
        TickReport(NOW, 1.0, TickResult((), ()), None, None, 0)
    )
    log = tmp_path / "bot.log"
    log.write_text("x\n", encoding="utf-8")
    client = TestClient(create_app(store, ApiInfo(NOW, "detect", "v", log), clock=lambda: NOW))
    (view,) = client.get("/state").json()["threats"]
    assert (view["fleet_id"], view["kind"], view["origin"], view["target"]) == (
        7,
        "attack",
        "9:9:9",
        "1:2:3",
    )
    assert (view["seconds_to_impact"], view["ship_count"]) == (1000.0, 5)

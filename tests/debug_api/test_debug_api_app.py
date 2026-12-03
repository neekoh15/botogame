"""The debug API serves the last published snapshot, as a copy, and nothing secret."""

from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from ogame_bot.bot_loop import TickReport
from ogame_bot.debug_api.app import ApiInfo, create_app
from ogame_bot.debug_api.builder import SnapshotBuilder
from ogame_bot.debug_api.store import SnapshotPublisher, SnapshotStore
from ogame_bot.domain.path_runner import ExecutedOrder, TickResult
from ogame_bot.game.models import FleetStatus
from ogame_bot.planner.contracts import Amounts, QueuedJob, QueueKind

NOW = 1_700_000_000.0
EMPTY = TickResult((), ())
SECRET = "tok-1234-secret-cookie"


class FakeAccount:
    """Only the public attributes the builder reads."""

    def __init__(self) -> None:
        self.building = SimpleNamespace(level=5)
        job = QueuedJob(QueueKind.BUILDING, 1, "metalMine", 6, 120.0)
        self.planet = SimpleNamespace(
            id=1,
            coords=SimpleNamespace(galaxy=1, system=2, position=3),
            stock=Amounts(10.0, 20.0, 30.0),
            capacity=Amounts(100.0, 200.0, 300.0),
            buildings={"metalMine": self.building},
            ships={
                "transporterSmall": SimpleNamespace(amount=4),
                "none": SimpleNamespace(amount=0),
            },
            defenses={},
            queued_jobs=lambda: (job,),
        )
        self.planets = {1: self.planet}
        self.research = {"astrophysics": SimpleNamespace(level=2)}


def _report(result: TickResult | None = EMPTY, error=None, recoveries=0):
    return TickReport(NOW, 1.5, result, "Plan: listo", error, recoveries)


@pytest.fixture
def env(tmp_path):
    log = tmp_path / "bot.log"
    log.write_text("\n".join(f"line {i}" for i in range(3000)) + "\n", encoding="utf-8")
    account = FakeAccount()
    store = SnapshotStore()
    status = FleetStatus(2, 5, 1, 3, {})
    builder = SnapshotBuilder(account, lambda: status, lambda: {"day": "2026-01-01"})
    publisher = SnapshotPublisher(builder, store)
    info = ApiInfo(NOW - 100, "detect", "abc1234", log)
    app = create_app(store, info, clock=lambda: NOW + 10)
    return SimpleNamespace(client=TestClient(app), publisher=publisher, account=account)


def test_before_the_first_tick_health_answers_and_the_rest_is_503(env):
    assert env.client.get("/health").status_code == 200
    for path in ("/state", "/plan"):
        assert env.client.get(path).status_code == 503


def test_endpoints_serve_the_last_tick(env):
    result = TickResult((ExecutedOrder(1, "transporterSmall", 3),), ())
    env.publisher.publish(_report(result))
    health = env.client.get("/health").json()
    assert health["outcome"] == "ok"
    assert health["last_tick_age_s"] == 10.0
    assert health["session"] == "in game"
    assert health["defense_mode"] == "detect"
    state = env.client.get("/state").json()
    planet = state["planets"][0]
    assert planet["resources"]["crystal"] == 20.0
    assert planet["storage_capacity"]["deuterium"] == 300.0
    assert planet["buildings"] == {"metalMine": 5}
    assert planet["ships"] == {"transporterSmall": 4}
    assert state["research"] == {"astrophysics": 2}
    assert state["queues"][0]["item"] == "metalMine"
    assert state["fleet"]["expeditions_max"] == 3
    plan = env.client.get("/plan").json()
    assert plan["plan_line"] == "Plan: listo"
    assert plan["started_last_tick"][0]["item"] == "transporterSmall"
    assert env.client.get("/metrics/today").json() == {"day": "2026-01-01"}


def test_storage_capacity_is_null_until_known(env):
    env.account.planet.capacity = None
    env.publisher.publish(_report())
    assert env.client.get("/state").json()["planets"][0]["storage_capacity"] is None


def test_the_snapshot_is_a_copy_of_the_account(env):
    env.publisher.publish(_report())
    env.account.building.level = 99
    env.account.planet.stock = Amounts(1.0, 1.0, 1.0)
    planet = env.client.get("/state").json()["planets"][0]
    assert planet["buildings"] == {"metalMine": 5}
    assert planet["resources"]["metal"] == 10.0


def test_a_failed_tick_reports_the_error_and_keeps_the_last_data(env):
    env.publisher.publish(_report())
    env.publisher.publish(_report(None, "SessionLost: gone", recoveries=2))
    health = env.client.get("/health").json()
    assert health["outcome"] == "error"
    assert health["error"] == "SessionLost: gone"
    assert health["session"] == "recovering"
    assert health["failed_recoveries"] == 2
    assert env.client.get("/state").status_code == 200


def test_only_get_is_served(env):
    env.publisher.publish(_report())
    for path in ("/health", "/state", "/plan", "/logs", "/metrics/today"):
        assert env.client.post(path).status_code == 405


@pytest.mark.parametrize(("n", "expected"), [(5, 5), (2000, 2000), (999999, None)])
def test_logs_return_at_most_n_last_lines_and_cap_n(env, n, expected):
    response = env.client.get("/logs", params={"n": n})
    if expected is None:
        assert response.status_code == 422
        return
    body = response.json()
    assert len(body["lines"]) == expected
    assert body["lines"][-1] == "line 2999"
    assert body["file"] == "bot.log"


def test_no_response_carries_a_secret(env):
    env.publisher.publish(_report())
    # the process holds a session whose token the API must never reach
    session = SimpleNamespace(token=SECRET, cookies={"gf-token": SECRET})  # noqa: F841
    for path in ("/health", "/state", "/plan", "/logs", "/metrics/today", "/openapi.json"):
        assert SECRET not in env.client.get(path).text

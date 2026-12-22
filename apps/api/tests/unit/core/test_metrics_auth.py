"""/metrics on the API and the gateway is closed to anyone without the metrics token."""

from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient

from backupvault.core.deps import get_container
from backupvault.system.router import health_router


def client(token: str) -> TestClient:
    app = FastAPI()
    app.include_router(health_router)
    stub = SimpleNamespace(settings=SimpleNamespace(metrics_token=token))
    app.dependency_overrides[get_container] = lambda: stub
    return TestClient(app)


def test_metrics_demand_the_token_when_one_is_configured() -> None:
    c = client("t" * 40)
    assert c.get("/metrics").status_code == 401
    assert c.get("/metrics", headers={"Authorization": "Bearer wrong"}).status_code == 401
    ok = c.get("/metrics", headers={"Authorization": "Bearer " + "t" * 40})
    assert ok.status_code == 200


def test_metrics_are_open_only_when_no_token_is_set() -> None:
    assert client("").get("/metrics").status_code == 200

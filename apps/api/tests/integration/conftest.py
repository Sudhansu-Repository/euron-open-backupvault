"""Integration harness: the real API, gateway and worker in this process against real
Postgres and Redis, and a real agent (installed by the real install.sh) on ``host-test``,
which drives real PostgreSQL, MySQL, SQLite, file trees, S3 (RustFS) and SFTP.

    make test-integration      (starts what is needed)

Safety: the suite recreates its database, so it refuses any database whose name does not
contain "test", and any non-local host unless ALLOW_REMOTE_TEST_DB=true.
"""

from __future__ import annotations

import asyncio
import os
import re
import socket
import threading
import time
import uuid
from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx
import pytest
import uvicorn
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from backupvault.audit.service import Actor
from backupvault.core.config import Settings
from backupvault.core.container import Container
from backupvault.core.security import hash_password
from backupvault.gateway.app import create_gateway_app
from backupvault.main import create_app
from backupvault.orgs import service as orgs
from backupvault.orgs.models import Membership, User
from backupvault.worker import Worker
from tests.integration.helpers import sh, until

pytestmark = pytest.mark.integration

TEST_DB = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+asyncpg://backupvault:backupvault@localhost:6342/backupvault_test",
)
TEST_REDIS = os.environ.get("TEST_REDIS_URL", "redis://localhost:6379/15")
PASSWORD = "Integration-Pass-123"
ROOT = Path(__file__).resolve().parents[4]
TERMINAL = ("succeeded", "partial", "failed", "cancelled")


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    for item in items:
        if "integration" in str(item.fspath):
            item.add_marker(pytest.mark.integration)


def _guard(url: str) -> None:
    parsed = urlparse(url.replace("+asyncpg", ""))
    if "test" not in (parsed.path or ""):
        raise RuntimeError(f"refusing {parsed.path!r}: the database name must contain 'test'")
    if parsed.hostname not in ("localhost", "127.0.0.1", "postgres") and (
        os.environ.get("ALLOW_REMOTE_TEST_DB") != "true"
    ):
        raise RuntimeError("refusing a non-local test database (set ALLOW_REMOTE_TEST_DB=true)")


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("0.0.0.0", 0))  # noqa: S104
        return int(s.getsockname()[1])


def _env_file(name: str, default: str = "") -> str:
    path = ROOT / "deploy" / "compose" / ".env"
    if path.exists():
        m = re.search(rf"^{name}=(.*)$", path.read_text(), re.MULTILINE)
        if m:
            return m.group(1).strip()
    return os.environ.get(name, default)


class Client:
    """One signed-in person talking to the API in-process."""

    def __init__(self, app: Any, token: str) -> None:
        self.http = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
            headers={"authorization": f"Bearer {token}"},
            timeout=120,
        )

    async def call(self, method: str, path: str, **kw: Any) -> httpx.Response:
        return await self.http.request(method, f"/api/v1{path}", **kw)

    async def ok(self, method: str, path: str, expect: int | None = None, **kw: Any) -> Any:
        r = await self.call(method, path, **kw)
        assert (r.status_code == expect) if expect else r.is_success, (
            f"{method} {path}: {r.status_code} {r.text}"
        )
        return r.json() if r.content and "json" in r.headers.get("content-type", "") else r

    async def get(self, path: str, **kw: Any) -> Any:
        return await self.ok("GET", path, **kw)

    async def post(self, path: str, body: Any = None, **kw: Any) -> Any:
        return await self.ok("POST", path, json=body, **kw)

    async def patch(self, path: str, body: Any, **kw: Any) -> Any:
        return await self.ok("PATCH", path, json=body, **kw)


@dataclass
class World:
    settings: Settings
    container: Container
    app: Any
    org_id: str
    admin: Client
    operator: Client
    viewer: Client
    server_id: str
    key_id: str
    policy_id: str
    dest: dict[str, str] = field(default_factory=dict)
    local_path: str = ""

    async def new_job(self, name: str, **body: Any) -> dict[str, Any]:
        payload = {
            "org_id": self.org_id,
            "name": name,
            "key_id": self.key_id,
            "policy_id": self.policy_id,
            "destination_ids": [self.dest["local"]],
            "schedule": {"kind": "manual"},
            "retry_max": 0,
            **body,
        }
        return await self.operator.post("/jobs", payload)  # type: ignore[no-any-return]

    async def connection(self, name: str, **body: Any) -> dict[str, Any]:
        return await self.operator.post(  # type: ignore[no-any-return]
            "/connections",
            {"org_id": self.org_id, "server_id": self.server_id, "name": name, **body},
        )

    async def run_and_wait(self, job_id: str, timeout_s: float = 240) -> dict[str, Any]:
        run = await self.operator.post(f"/jobs/{job_id}/run")
        return await self.wait_run(run["id"], timeout_s)

    async def wait_run(self, run_id: str, timeout_s: float = 240) -> dict[str, Any]:
        async def done() -> Any:
            r = await self.admin.get(f"/runs/{run_id}")
            return r if r["status"] in TERMINAL else None

        return await until(done, f"run {run_id}", timeout_s)  # type: ignore[no-any-return]

    async def wait_verified(self, run_id: str, timeout_s: float = 240) -> dict[str, Any]:
        async def done() -> Any:
            r = await self.admin.get(f"/runs/{run_id}")
            arts = r["artifacts"]
            return r if arts and all(a["status"] == "verified" for a in arts) else None

        return await until(done, f"verification of {run_id}", timeout_s)  # type: ignore[no-any-return]

    async def restore(
        self, run_id: str, target: dict[str, Any], *, overwrite: bool = False, **plan: Any
    ) -> dict[str, Any]:
        p = await self.operator.post(
            "/restores/plan",
            {"org_id": self.org_id, "run_id": run_id, "target": target, **plan},
        )
        return await self.execute_restore(p, overwrite=overwrite)

    async def execute_restore(
        self, plan: dict[str, Any], *, overwrite: bool = False, confirm: str | None = None
    ) -> dict[str, Any]:
        body = {
            "plan_hash": plan["plan_hash"],
            "overwrite": overwrite,
            "confirm_text": confirm if confirm is not None else plan["plan"]["confirm_phrase"],
        }
        await self.operator.post(f"/restores/{plan['id']}/execute", body)

        async def done() -> Any:
            r = await self.admin.get(f"/restores/{plan['id']}")
            return r if r["status"] in ("succeeded", "failed", "cancelled") else None

        return await until(done, "the restore", 240)  # type: ignore[no-any-return]


@pytest.fixture(scope="session")
async def database() -> AsyncIterator[str]:
    _guard(TEST_DB)
    name = TEST_DB.rsplit("/", 1)[1]
    engine = create_async_engine(
        TEST_DB.rsplit("/", 1)[0] + "/postgres", isolation_level="AUTOCOMMIT"
    )
    async with engine.connect() as conn:
        await conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        await conn.execute(text(f'CREATE DATABASE "{name}"'))
    await engine.dispose()
    from backupvault.migrations.runner import upgrade

    await asyncio.to_thread(upgrade, TEST_DB)
    yield TEST_DB


@pytest.fixture(scope="session")
def settings(database: str, tmp_path_factory: pytest.TempPathFactory) -> Settings:
    port = _free_port()
    return Settings(
        environment="test",
        database_url=database,
        redis_url=TEST_REDIS,
        session_secret="test-only-session-secret-with-32-plus-bytes",
        local_master_key="test-only-master-key-with-32-plus-bytes-ok",
        local_storage_dir=str(tmp_path_factory.mktemp("objects")),
        agent_gateway_url=f"http://host.docker.internal:{port}",
        agent_binaries_dir=str(ROOT / "apps" / "api" / ".data" / "agent-bin"),
        agent_poll_wait_s=5,
        agent_heartbeat_s=3,
        worker_poll_interval_s=0.3,
        worker_metrics_port=0,
        run_retry_backoff_s=2,
        repair_backoff_s=1,
        recovery_network="backupvault_default",
        smtp_host="localhost",
        smtp_port=int(_env_file("BACKUPVAULT_MAILPIT_SMTP_PORT", "6326")),
        notify_allow_private=True,
        key_mode=os.environ.get("TEST_KEY_MODE", "local"),
        storage=os.environ.get("TEST_STORAGE", "local"),
        aws_endpoint_url=os.environ.get("TEST_AWS_ENDPOINT"),
        s3_force_path_style=True,
        kms_key_id=os.environ.get("TEST_KMS_KEY_ID", "alias/backupvault-local"),
        objects_bucket=os.environ.get("TEST_OBJECTS_BUCKET", "backupvault-local-objects"),
    )


@pytest.fixture(scope="session")
def gateway(settings: Settings) -> Iterator[int]:
    port = int(urlparse(settings.agent_gateway_url).port or 0)
    server = uvicorn.Server(
        uvicorn.Config(
            create_gateway_app(settings),
            host="0.0.0.0",  # noqa: S104 agents in containers must reach it
            port=port,
            log_level="warning",
        )
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.time() + 30
    while time.time() < deadline:
        try:
            if httpx.get(f"http://127.0.0.1:{port}/healthz", timeout=1).status_code == 200:
                break
        except httpx.HTTPError:
            time.sleep(0.1)
    yield port
    server.should_exit = True
    thread.join(timeout=10)


@pytest.fixture(scope="session")
async def world(settings: Settings, gateway: int) -> AsyncIterator[World]:
    container = Container.build(settings)
    app = create_app(settings, container)
    app.state.container = container
    stop = asyncio.Event()
    worker = Worker(container, settings, name="integration")
    worker_task = asyncio.create_task(worker.serve(stop))

    async with container.db.sessionmaker() as session:
        people: dict[str, User] = {}
        for role in ("admin", "operator", "viewer"):
            u = User(
                email=f"{role}@integration.test",
                name=role.title(),
                role="user",
                password_hash=hash_password(PASSWORD),
            )
            session.add(u)
            people[role] = u
        await session.flush()
        org = await orgs.create_for(
            session, people["admin"], "Integration Org", Actor(people["admin"].id, "admin", "user")
        )
        for role in ("operator", "viewer"):
            session.add(Membership(org_id=org.id, user_id=people[role].id, role=role))
        await session.commit()
        org_id = str(org.id)

    async def sign_in(role: str) -> Client:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as h:
            r = await h.post(
                "/api/v1/auth/login",
                json={"email": f"{role}@integration.test", "password": PASSWORD},
            )
            assert r.status_code == 200, r.text
            return Client(app, r.json()["session_token"])

    admin, operator, viewer = (
        await sign_in("admin"),
        await sign_in("operator"),
        await sign_in("viewer"),
    )

    # A real agent, installed with the real installer, on the test host.
    sh(
        "pkill -f 'backupvault-agent run' || true; rm -rf /etc/backupvault /var/lib/backupvault/*",
        check=False,
    )
    created = await admin.post("/servers", {"org_id": org_id, "name": "host-test"})
    token = re.search(
        r"token=([^\"&]+)",
        created["install"]["command"] if "install" in created else created["command"],
    )
    assert token, created
    gw = settings.agent_gateway_url
    sh(
        f'curl -fsSL "{gw}/agent/v1/install.sh?token={token.group(1)}" | BACKUPVAULT_NO_SERVICE=1 sh',
        timeout=180,
    )
    sh(
        "cd /var/lib/backupvault && "
        "nohup backupvault-agent run --config /etc/backupvault/agent.json >/tmp/agent.log 2>&1 &"
        " sleep 1",
    )

    async def ready() -> Any:
        s = await admin.get(f"/servers/{created['id']}")
        return s["status"] == "ready"

    await until(ready, "the test host's agent to enroll", 120)

    key = await admin.post("/keys", {"org_id": org_id, "name": "Integration key"})
    policy = await admin.post("/policies", {"org_id": org_id, "name": "Keep seven", "keep_last": 7})
    suffix = uuid.uuid4().hex[:6]
    dest: dict[str, str] = {}
    specs: dict[str, dict[str, Any]] = {
        "local": {"kind": "local", "config": {"path": f"/vault/it-{suffix}"}},
        "s3": {
            "kind": "s3",
            "config": {
                "bucket": f"it-{suffix}",
                "endpoint": "http://rustfs:9000",
                "region": "us-east-1",
                "prefix": "backupvault",
                "create_bucket": True,
            },
            "secrets": {"access_key_id": "rustfs-test", "secret_access_key": "rustfs-test-secret"},
        },
        "sftp": {
            "kind": "sftp",
            "config": {
                "host": "sftp",
                "port": 22,
                "username": "backup",
                "path": f"/home/backup/backups/it-{suffix}",
            },
            "secrets": {"password": _env_file("BACKUPVAULT_SFTP_PASSWORD")},
        },
    }
    for name, spec in specs.items():
        d = await admin.post(
            "/destinations", {"org_id": org_id, "name": f"it {name} {suffix}", **spec}
        )
        dest[name] = d["id"]

    w = World(
        settings,
        container,
        app,
        org_id,
        admin,
        operator,
        viewer,
        created["id"],
        key["id"],
        policy["id"],
        dest,
        specs["local"]["config"]["path"],
    )
    yield w

    stop.set()
    await asyncio.wait_for(worker_task, timeout=60)
    sh("pkill -f 'backupvault-agent run' || true", check=False)
    for c in (admin, operator, viewer):
        await c.http.aclose()
    await container.close()

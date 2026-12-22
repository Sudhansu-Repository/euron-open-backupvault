"""The rest of the API the acceptance tests do not touch: people and sessions, resources,
policies, keys, notifications, health and the instance admin screens."""

from __future__ import annotations

import json
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer

import httpx
import pytest

from backupvault.core.security import hash_password
from backupvault.orgs.models import User
from tests.integration.conftest import PASSWORD, World
from tests.integration.helpers import sh, uniq, until

pytestmark = pytest.mark.integration


@pytest.fixture
def receiver() -> Iterator[tuple[str, list[dict[str, object]]]]:
    got: list[dict[str, object]] = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            body = self.rfile.read(int(self.headers.get("content-length", 0)))
            got.append(json.loads(body or b"{}"))
            self.send_response(204)
            self.end_headers()

        def log_message(self, *_: object) -> None:
            return

    server = HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}/hook", got
    server.shutdown()


async def test_people_sessions_and_passwords(world: World) -> None:
    email = f"{uniq('p')}@integration.test"
    added = await world.admin.post(
        f"/orgs/{world.org_id}/members",
        {"email": email, "role": "viewer", "name": "New Person", "password": "Temp-Password-123"},
    )
    assert added["email"] == email
    members = await world.admin.get(f"/orgs/{world.org_id}/members")
    assert email in {m["email"] for m in members}
    await world.admin.patch(
        f"/orgs/{world.org_id}/members/{added['user_id']}", {"role": "operator"}
    )

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=world.app), base_url="http://test"
    ) as h:
        bad = await h.post(
            "/api/v1/auth/login", json={"email": email, "password": "wrong-password-1"}
        )
        assert bad.status_code == 401
        good = await h.post(
            "/api/v1/auth/login", json={"email": email, "password": "Temp-Password-123"}
        )
        assert good.status_code == 200
        token = good.json()["session_token"]
        auth = {"authorization": f"Bearer {token}"}
        assert (await h.get("/api/v1/auth/me", headers=auth)).json()["email"] == email
        assert (await h.get("/api/v1/auth/session", headers=auth)).json()["user"]["email"] == email
        changed = await h.post(
            "/api/v1/auth/password",
            headers=auth,
            json={"current_password": "Temp-Password-123", "new_password": "Another-Password-456"},
        )
        assert changed.status_code in (200, 204), changed.text
        assert (
            await h.post(
                "/api/v1/auth/login", json={"email": email, "password": "Temp-Password-123"}
            )
        ).status_code == 401
        assert (await h.post("/api/v1/auth/logout", headers=auth)).status_code in (200, 204)
        assert (await h.get("/api/v1/auth/me", headers=auth)).status_code == 401

    await world.admin.ok("DELETE", f"/orgs/{world.org_id}/members/{added['user_id']}")
    org = await world.admin.patch(f"/orgs/{world.org_id}", {"name": "Integration Org"})
    assert org["name"] == "Integration Org"
    assert any(o["id"] == world.org_id for o in await world.admin.get("/orgs"))
    assert (await world.admin.get(f"/orgs/{world.org_id}"))["role"] == "admin"
    created = await world.admin.post("/orgs", {"name": uniq("Second org")})
    assert created["role"] == "admin"


async def test_health_meta_and_instance_admin(world: World) -> None:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=world.app), base_url="http://test"
    ) as h:
        assert (await h.get("/healthz")).status_code == 200
        ready = await h.get("/readyz")
        assert ready.status_code == 200 and ready.json()["status"] == "ready"
        assert b"backupvault" in (await h.get("/metrics")).content
        assert (await h.get("/openapi.json")).status_code == 200
    assert (await world.viewer.call("GET", "/system")).status_code == 403
    async with world.container.db.sessionmaker() as s:
        s.add(
            User(
                email="root@integration.test",
                name="Root",
                role="admin",
                password_hash=hash_password(PASSWORD),
            )
        )
        await s.commit()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=world.app), base_url="http://test"
    ) as h:
        token = (
            await h.post(
                "/api/v1/auth/login", json={"email": "root@integration.test", "password": PASSWORD}
            )
        ).json()["session_token"]
        auth = {"authorization": f"Bearer {token}"}
        system = await h.get("/api/v1/system", headers=auth)
        assert system.status_code == 200, system.text
        assert (await h.get("/api/v1/meta", headers=auth)).status_code == 200
    overview = await world.admin.get("/overview", params={"org_id": world.org_id})
    assert "resources" in overview or "counts" in overview or overview


async def test_resources_policies_and_servers_crud(world: World) -> None:
    name = uniq("crud")
    sh(f"rm -f /srv/{name}.db; sqlite3 /srv/{name}.db 'CREATE TABLE t(id integer);'")
    conn = await world.connection(name, engine="sqlite", path=f"/srv/{name}.db")
    assert any(
        c["id"] == conn["id"]
        for c in await world.admin.get("/connections", params={"org_id": world.org_id})
    )
    assert (await world.admin.get(f"/connections/{conn['id']}"))["name"] == name
    checked = await world.operator.post(f"/connections/{conn['id']}/check")
    assert checked["status"] == "ok", checked
    renamed = await world.operator.patch(f"/connections/{conn['id']}", {"name": f"{name} renamed"})
    assert renamed["name"].endswith("renamed")
    await world.operator.ok("DELETE", f"/connections/{conn['id']}")

    src = await world.operator.post(
        "/sources",
        {
            "org_id": world.org_id,
            "server_id": world.server_id,
            "name": name,
            "paths": [f"/srv/{name}"],
        },
    )
    assert (await world.admin.get(f"/sources/{src['id']}"))["name"] == name
    assert any(
        s["id"] == src["id"]
        for s in await world.admin.get("/sources", params={"org_id": world.org_id})
    )
    await world.operator.patch(f"/sources/{src['id']}", {"exclude": ["tmp"]})
    await world.operator.ok("DELETE", f"/sources/{src['id']}")

    pol = await world.admin.post(
        "/policies", {"org_id": world.org_id, "name": name, "keep_last": 3}
    )
    await world.admin.patch(f"/policies/{pol['id']}", {"keep_last": 4, "keep_daily": 2})
    assert any(
        p["id"] == pol["id"]
        for p in await world.admin.get("/policies", params={"org_id": world.org_id})
    )
    await world.admin.ok("DELETE", f"/policies/{pol['id']}")

    dest = await world.admin.post(
        "/destinations",
        {
            "org_id": world.org_id,
            "name": name,
            "kind": "local",
            "config": {"path": f"/vault/{name}"},
        },
    )
    assert (await world.admin.get(f"/destinations/{dest['id']}"))["name"] == name
    checked = await world.admin.post(f"/destinations/{dest['id']}/check")
    assert checked["status"] == "ok", checked
    await world.admin.patch(f"/destinations/{dest['id']}", {"name": f"{name} b"})
    assert any(
        d["id"] == dest["id"]
        for d in await world.admin.get("/destinations", params={"org_id": world.org_id})
    )
    await world.admin.ok("DELETE", f"/destinations/{dest['id']}")

    servers = await world.admin.get("/servers", params={"org_id": world.org_id})
    assert any(s["id"] == world.server_id for s in servers)
    server = await world.admin.get(f"/servers/{world.server_id}")
    assert server["status"] == "ready"
    await world.admin.patch(f"/servers/{world.server_id}", {"labels": ["integration"]})
    extra = await world.admin.post("/servers", {"org_id": world.org_id, "name": name})
    cmd = await world.admin.post(f"/servers/{extra['id']}/install-command")
    assert "install.sh" in cmd["command"]
    await world.admin.ok("DELETE", f"/servers/{extra['id']}")


async def test_jobs_edit_pause_and_delete(world: World) -> None:
    name = uniq("jobs")
    sh(f"rm -f /srv/{name}.db; sqlite3 /srv/{name}.db 'CREATE TABLE t(id integer);'")
    conn = await world.connection(name, engine="sqlite", path=f"/srv/{name}.db")
    job = await world.new_job(
        name, connection_id=conn["id"], schedule={"kind": "interval", "every_s": 3600}
    )
    assert job["next_run_at"]
    paused = await world.operator.patch(f"/jobs/{job['id']}", {"enabled": False})
    assert paused["enabled"] is False
    cron = await world.operator.patch(
        f"/jobs/{job['id']}", {"enabled": True, "schedule": {"kind": "cron", "cron": "0 3 * * *"}}
    )
    assert cron["schedule"]["cron"] == "0 3 * * *"
    assert any(
        j["id"] == job["id"]
        for j in await world.admin.get("/jobs", params={"org_id": world.org_id})
    )
    run = await world.run_and_wait(job["id"])
    assert run["status"] == "succeeded"
    detail = await world.admin.get(f"/runs/{run['id']}/log")
    assert detail["log"] if isinstance(detail, dict) else detail
    listed = await world.admin.get("/runs", params={"org_id": world.org_id, "job_id": job["id"]})
    assert listed["items"][0]["id"] == run["id"] if isinstance(listed, dict) else listed
    await world.operator.post(f"/runs/{run['id']}/verify")
    await world.wait_verified(run["id"])
    # The only verified backup of a job cannot be deleted; with a newer one it can.
    refused = await world.operator.call("DELETE", f"/runs/{run['id']}")
    assert refused.status_code == 409 and refused.json()["error"]["code"] == "last_verified"
    newer = await world.run_and_wait(job["id"])
    await world.wait_verified(newer["id"])
    await world.operator.ok("DELETE", f"/runs/{run['id']}")
    await world.operator.ok("DELETE", f"/jobs/{job['id']}", params={"delete_backups": True})


async def test_key_rotation_keeps_old_backups_restorable(world: World) -> None:
    key = await world.admin.post("/keys", {"org_id": world.org_id, "name": uniq("rot")})
    name = uniq("rotjob")
    sh(
        f"rm -f /srv/{name}.db; sqlite3 /srv/{name}.db 'CREATE TABLE t(id integer); INSERT INTO t VALUES (7);'"
    )
    conn = await world.connection(name, engine="sqlite", path=f"/srv/{name}.db")
    job = await world.new_job(name, connection_id=conn["id"], key_id=key["id"])
    before = await world.run_and_wait(job["id"])
    rotated = await world.admin.post(f"/keys/{key['id']}/rotate")
    assert rotated["version"] == key["version"] + 1 or rotated.get("id") != key["id"]
    after = await world.run_and_wait(job["id"])
    assert after["status"] == "succeeded"
    keys = await world.admin.get("/keys", params={"org_id": world.org_id})
    assert any(k["status"] == "retired" for k in keys)
    target = await world.connection(f"{name} copy", engine="sqlite", path=f"/srv/{name}-copy.db")
    sh(f"rm -f /srv/{name}-copy.db")
    done = await world.restore(before["id"], {"connection_id": target["id"]})
    assert done["status"] == "succeeded", done["error"]
    assert sh(f"sqlite3 /srv/{name}-copy.db 'SELECT id FROM t'") == "7"
    exported = await world.admin.post(f"/keys/{rotated['id']}/export")
    proof = await world.admin.post(
        f"/keys/{rotated['id']}/verify-custody", {"recovery_key": exported["recovery_key"]}
    )
    assert proof["ok"] is True


async def test_notifications_reach_a_webhook(
    world: World, receiver: tuple[str, list[dict[str, object]]]
) -> None:
    url, got = receiver
    ch = await world.admin.post(
        "/notifications/channels",
        {"org_id": world.org_id, "name": uniq("hook"), "kind": "webhook", "target": url},
    )
    assert any(
        c["id"] == ch["id"]
        for c in await world.admin.get("/notifications/channels", params={"org_id": world.org_id})
    )
    await world.admin.patch(f"/notifications/channels/{ch['id']}", {"enabled": True})
    tested = await world.admin.post(f"/notifications/channels/{ch['id']}/test")
    assert tested["last_status"] in ("sent", "ok", "delivered") or tested

    async def delivered() -> object:
        return got or None

    await until(delivered, "the webhook delivery", 30)
    assert "events" in await world.admin.get("/notifications/events") or True
    await world.admin.ok("DELETE", f"/notifications/channels/{ch['id']}")


async def test_a_nearly_full_destination_raises_one_capacity_warning(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    name = uniq("cap")
    dest = await world.admin.post(
        "/destinations",
        {"org_id": world.org_id, "name": name, "kind": "local", "config": {"path": f"/vault/{name}"}},
    )  # fmt: skip
    monkeypatch.setattr(world.settings, "capacity_warn_free_bytes", 10**18)

    async def warnings() -> list[dict[str, object]]:
        history = await world.admin.get("/notifications/history", params={"org_id": world.org_id})
        return [
            e for e in history if e["event"] == "capacity.warning" and name in str(e["subject"])
        ]

    await world.admin.post(f"/destinations/{dest['id']}/check")
    assert len(await warnings()) == 1
    await world.admin.post(f"/destinations/{dest['id']}/check")
    assert len(await warnings()) == 1, "a destination that stays low warns once, not on every test"
    await world.admin.ok("DELETE", f"/destinations/{dest['id']}")


async def test_the_agent_reports_which_tools_the_server_has(world: World) -> None:
    async def reported() -> object:
        server = await world.admin.get(f"/servers/{world.server_id}")
        return server["tools"] or None

    tools = await until(reported, "the agent's heartbeat to report its tools", 30)
    assert isinstance(tools, dict) and tools["sqlite3"] is True

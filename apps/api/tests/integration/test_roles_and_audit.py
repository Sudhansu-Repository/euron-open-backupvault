"""B9: viewers cannot restore or delete, operators cannot manage keys or destinations, and
every mutation lands in the audit log."""

from __future__ import annotations

import pytest

from tests.integration.conftest import World
from tests.integration.helpers import sh, uniq

pytestmark = pytest.mark.integration


async def test_roles_and_audit(world: World) -> None:
    name = uniq("b9")
    sh(
        f"rm -f /srv/{name}.db; sqlite3 /srv/{name}.db 'CREATE TABLE t(id integer); INSERT INTO t VALUES (1);'"
    )
    conn = await world.connection(name, engine="sqlite", path=f"/srv/{name}.db")
    job = await world.new_job(f"b9 {name}", connection_id=conn["id"])
    run = await world.run_and_wait(job["id"])
    assert run["status"] == "succeeded", run["error"]
    target = await world.connection(f"{name} copy", engine="sqlite", path=f"/srv/{name}-copy.db")

    # A viewer can read everything and change nothing.
    assert (
        await world.viewer.call("GET", "/jobs", params={"org_id": world.org_id})
    ).status_code == 200
    plan = {"org_id": world.org_id, "run_id": run["id"], "target": {"connection_id": target["id"]}}
    for method, path, body in (
        ("POST", "/restores/plan", plan),
        ("DELETE", f"/runs/{run['id']}", None),
        ("POST", f"/jobs/{job['id']}/run", None),
        ("DELETE", f"/jobs/{job['id']}", None),
        ("POST", f"/runs/{run['id']}/protect", {"protected": True}),
    ):
        r = await world.viewer.call(method, path, json=body)
        assert r.status_code == 403, f"viewer {method} {path}: {r.status_code} {r.text}"

    # An operator runs backups and restores but does not manage keys, destinations or people.
    for method, path, body in (
        ("POST", "/keys", {"org_id": world.org_id, "name": "nope"}),
        ("POST", f"/keys/{world.key_id}/rotate", None),
        ("POST", f"/keys/{world.key_id}/export", None),
        (
            "POST",
            "/destinations",
            {
                "org_id": world.org_id,
                "name": "nope",
                "kind": "local",
                "config": {"path": "/vault/nope"},
            },
        ),
        ("DELETE", f"/destinations/{world.dest['local']}", None),
        (
            "POST",
            f"/orgs/{world.org_id}/members",
            {"email": "x@integration.test", "role": "viewer"},
        ),
    ):
        r = await world.operator.call(method, path, json=body)
        assert r.status_code == 403, f"operator {method} {path}: {r.status_code} {r.text}"
    assert (await world.operator.call("POST", f"/jobs/{job['id']}/run")).status_code in (
        200,
        201,
        202,
    )

    # Nobody outside the organization sees it.
    outsider = await world.admin.call(
        "GET", "/jobs", params={"org_id": "00000000-0000-0000-0000-000000000001"}
    )
    assert outsider.status_code in (403, 404)

    audit = await world.admin.get("/audit", params={"org_id": world.org_id, "limit": 200})
    items = audit["items"] if isinstance(audit, dict) and "items" in audit else audit
    actions = {e["action"] for e in items}
    for expected in ("job.created", "run.queued", "connection.created"):
        assert expected in actions, (expected, sorted(actions))
    # Reading the log is itself restricted to admins.
    assert (
        await world.viewer.call("GET", "/audit", params={"org_id": world.org_id})
    ).status_code == 403

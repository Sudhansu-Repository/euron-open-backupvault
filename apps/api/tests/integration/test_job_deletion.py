"""Deleting a job never strands its stored backups: it is refused while copies remain,
unless the caller asks to delete them too, and protected backups block even that."""

from __future__ import annotations

import pytest

from tests.integration.conftest import World
from tests.integration.helpers import sh, uniq, until

pytestmark = pytest.mark.integration


async def test_a_job_with_stored_backups_is_not_deleted_silently(world: World) -> None:
    name = uniq("deljob")
    path = f"/srv/{name}.db"
    sh(f'rm -f {path}; sqlite3 {path} "CREATE TABLE t(id integer); INSERT INTO t VALUES (1);"')
    conn = await world.connection(name, engine="sqlite", path=path)
    job = await world.new_job(f"job {name}", connection_id=conn["id"])
    run = await world.run_and_wait(job["id"])
    await world.wait_verified(run["id"])
    detail = await world.admin.get(f"/runs/{run['id']}")
    keys = [a["object_key"] for a in detail["artifacts"] if a.get("object_key")]
    assert keys, "the run stored at least one copy"

    def stored(key: str) -> str:
        return sh(
            f"find /vault -name '{key.rsplit('/', 1)[-1]}' 2>/dev/null | head -1", check=False
        )

    assert all(stored(k) for k in keys), "the copies exist on the local destination"

    refused = await world.operator.call("DELETE", f"/jobs/{job['id']}")
    assert refused.status_code == 409 and refused.json()["error"]["code"] == "job_has_backups"

    await world.operator.post(f"/runs/{run['id']}/protect", {"protected": True})
    protected = await world.operator.call(
        "DELETE", f"/jobs/{job['id']}", params={"delete_backups": True}
    )
    assert protected.status_code == 409 and protected.json()["error"]["code"] == "protected"
    await world.operator.post(f"/runs/{run['id']}/protect", {"protected": False})

    gone = await world.operator.call(
        "DELETE", f"/jobs/{job['id']}", params={"delete_backups": True}
    )
    assert gone.status_code == 204, gone.text
    assert (await world.admin.call("GET", f"/jobs/{job['id']}")).status_code == 404
    audit = await world.admin.get("/audit", params={"org_id": world.org_id})
    items = audit["items"] if isinstance(audit, dict) else audit
    assert any(e["action"] == "job.deleted" for e in items)

    async def objects_gone() -> bool:
        return not any(stored(k) for k in keys)

    await until(objects_gone, "the stored objects to be removed", 30)


async def test_a_job_without_backups_deletes_plainly(world: World) -> None:
    name = uniq("deljob2")
    path = f"/srv/{name}.db"
    sh(f'rm -f {path}; sqlite3 {path} "CREATE TABLE t(id integer);"')
    conn = await world.connection(name, engine="sqlite", path=path)
    job = await world.new_job(f"job {name}", connection_id=conn["id"])
    done = await world.operator.call("DELETE", f"/jobs/{job['id']}")
    assert done.status_code == 204, done.text

"""B7 and B8: replication survives a destination being down and repairs the missing copy;
a retried run leaves no duplicate or partial artifact."""

from __future__ import annotations

import pytest

from tests.integration.conftest import World
from tests.integration.helpers import PG_SOURCE, pg, sh, uniq, until

pytestmark = pytest.mark.integration


async def _sqlite_conn(world: World, name: str) -> dict:  # type: ignore[type-arg]
    path = f"/srv/{name}.db"
    sh(f'rm -f {path}; sqlite3 {path} "CREATE TABLE t(id integer); INSERT INTO t VALUES (1),(2);"')
    return await world.connection(name, engine="sqlite", path=path)


async def test_replication_survives_destination_down(world: World) -> None:
    name = uniq("b7")
    broken = await world.admin.post(
        "/destinations",
        {
            "org_id": world.org_id,
            "name": f"offsite {name}",
            "kind": "sftp",
            "config": {
                "host": "sftp",
                "port": 2299,
                "username": "backup",
                "path": f"/home/backup/backups/{name}",
            },
            "secrets": {"password": "x"},
        },
    )
    conn = await _sqlite_conn(world, name)
    job = await world.new_job(
        f"b7 {name}", connection_id=conn["id"], destination_ids=[world.dest["local"], broken["id"]]
    )
    run = await world.run_and_wait(job["id"])
    assert run["status"] == "partial", run
    by = {a["destination_id"]: a["status"] for a in run["artifacts"]}
    assert by[world.dest["local"]] in ("available", "verified")
    assert by[broken["id"]] not in ("available", "verified")
    assert run["restorable"] is True  # one good copy is enough to restore

    # The destination comes back (the port is fixed): the missing copy is repaired.
    sftp = await world.admin.get(f"/destinations/{world.dest['sftp']}")
    await world.admin.patch(
        f"/destinations/{broken['id']}",
        {
            "config": {
                "host": "sftp",
                "port": 22,
                "username": "backup",
                "path": f"/home/backup/backups/{name}",
            },
            "secrets": {
                "password": sftp.get("password", "")
                or __import__("tests.integration.conftest", fromlist=["_env_file"])._env_file(
                    "BACKUPVAULT_SFTP_PASSWORD"
                )
            },
        },
    )

    # A new host key must be trusted once, on purpose: test the destination.
    checked = await world.admin.post(f"/destinations/{broken['id']}/check")
    assert checked["status"] == "ok", checked

    async def repaired() -> object:
        r = await world.admin.get(f"/runs/{run['id']}")
        return r if all(a["status"] in ("available", "verified") for a in r["artifacts"]) else None

    fixed = await until(repaired, "the missing copy to be repaired", 240)
    assert {a["destination_id"] for a in fixed["artifacts"]} == {world.dest["local"], broken["id"]}


async def test_retry_is_idempotent(world: World) -> None:
    db = uniq("b8")
    conn = await world.connection(
        f"src {db}", engine="postgresql", host="pg-source", port=5432, database=db,
        username=PG_SOURCE["user"], password=PG_SOURCE["password"],
    )  # fmt: skip
    job = await world.new_job(f"b8 {db}", connection_id=conn["id"], retry_max=3)
    run = await world.operator.post(f"/jobs/{job['id']}/run")

    async def failed_once() -> object:
        r = await world.admin.get(f"/runs/{run['id']}")
        return (
            r if r["attempt"] >= 1 and r["status"] in ("queued", "failed") and r["error"] else None
        )

    await until(failed_once, "the first attempt to fail", 120)
    pg(PG_SOURCE, "postgres", f"CREATE DATABASE {db}")  # the cause goes away before the retry
    pg(PG_SOURCE, db, "CREATE TABLE t(id int)")
    done = await world.wait_run(run["id"], 240)
    assert done["status"] == "succeeded", done
    assert done["attempt"] >= 2
    assert len(done["artifacts"]) == 1
    leftovers = sh(f"find {world.local_path} -name '*.tmp*' -o -name '*.part' | head")
    assert leftovers == ""
    key = done["artifacts"][0]["object_key"]
    assert sh(f"ls {world.local_path}/{key} | wc -l") == "1"

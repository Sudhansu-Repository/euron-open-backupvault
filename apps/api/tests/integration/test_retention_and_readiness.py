"""B4 and B6: retention never deletes the last verified backup or a protected one, and the
Recovery Readiness Score moves with evidence."""

from __future__ import annotations

import pytest

from tests.integration.conftest import World
from tests.integration.helpers import sh, uniq, until

pytestmark = pytest.mark.integration


async def _sqlite_job(
    world: World, name: str, policy_id: str | None = None, **body: object
) -> dict:  # type: ignore[type-arg]
    path = f"/srv/{name}.db"
    sh(
        f'rm -f {path}; sqlite3 {path} "CREATE TABLE notes(id integer primary key, body text); '
        "INSERT INTO notes(body) VALUES ('a'), ('b'), ('c');\""
    )
    conn = await world.connection(name, engine="sqlite", path=path)
    job = await world.new_job(
        f"job {name}", connection_id=conn["id"], policy_id=policy_id or world.policy_id, **body
    )
    return job  # type: ignore[no-any-return]


async def _artifact_statuses(world: World, run_id: str) -> list[str]:
    run = await world.admin.get(f"/runs/{run_id}")
    return [a["status"] for a in run["artifacts"]]


async def test_retention_protects_last_verified_and_protected(world: World) -> None:
    policy = await world.admin.post(
        "/policies", {"org_id": world.org_id, "name": uniq("keep one"), "keep_last": 1}
    )
    job = await _sqlite_job(world, uniq("b4"), policy["id"])
    first = await world.run_and_wait(job["id"])
    await world.wait_verified(first["id"])
    await world.operator.post(f"/runs/{first['id']}/protect", {"protected": True})
    second = await world.run_and_wait(job["id"])
    third = await world.run_and_wait(job["id"])
    await world.wait_verified(third["id"])

    async def second_gone() -> bool:
        return set(await _artifact_statuses(world, second["id"])) <= {"deleting", "deleted"}

    # keep_last=1 keeps the newest; the protected older one stays; the one between goes.
    await until(second_gone, "retention to remove the unprotected older backup", 120)
    assert set(await _artifact_statuses(world, first["id"])) == {"verified"}
    assert set(await _artifact_statuses(world, third["id"])) == {"verified"}


async def test_readiness_score_and_recovery_test(world: World) -> None:
    checks = [{"name": "notes are there", "sql": "SELECT count(*) FROM notes", "expect": "3"}]
    job = await _sqlite_job(world, uniq("b6"), recovery_checks=checks)
    run = await world.run_and_wait(job["id"])
    await world.wait_verified(run["id"])

    never = (await world.admin.get(f"/jobs/{job['id']}"))["readiness"]
    assert never["never_tested"] is True
    assert never["score"] < 100 and never["level"] != "ready"

    test = await world.operator.post(f"/jobs/{job['id']}/recovery-test")

    async def finished() -> object:
        t = await world.admin.get(f"/recovery-tests/{test['id']}")
        return t if t["status"] in ("passed", "failed", "error") else None

    done = await until(finished, "the recovery test", 240)
    assert done["status"] == "passed", done
    after = (await world.admin.get(f"/jobs/{job['id']}"))["readiness"]
    assert after["never_tested"] is False
    assert after["score"] > never["score"]

    # A failing check lowers it and raises an alert.
    await world.admin.post(
        "/notifications/channels",
        {
            "org_id": world.org_id,
            "name": uniq("alerts"),
            "kind": "email",
            "target": "ops@integration.test",
        },
    )
    bad = await _sqlite_job(
        world,
        uniq("b6bad"),
        recovery_checks=[
            {"name": "impossible", "sql": "SELECT count(*) FROM notes", "expect": "99"}
        ],
    )
    bad_run = await world.run_and_wait(bad["id"])
    await world.wait_verified(bad_run["id"])
    t2 = await world.operator.post(f"/jobs/{bad['id']}/recovery-test")

    async def finished2() -> object:
        t = await world.admin.get(f"/recovery-tests/{t2['id']}")
        return t if t["status"] in ("passed", "failed", "error") else None

    failed = await until(finished2, "the failing recovery test", 240)
    assert failed["status"] == "failed"
    low = (await world.admin.get(f"/jobs/{bad['id']}"))["readiness"]
    assert low["score"] < after["score"]

    async def alerted() -> object:
        h = await world.admin.get("/notifications/history", params={"org_id": world.org_id})
        return [e for e in h if e["event"] == "recovery.failed" and bad["name"] in e["subject"]]

    assert await until(alerted, "the recovery failure alert", 60)

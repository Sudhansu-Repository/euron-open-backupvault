"""A restore or recovery test whose worker died is failed by the housekeeping sweep, so it
does not show 'running' forever and the next recovery test of the job can start."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest

from backupvault.recovery import service as recovery
from backupvault.recovery.models import RecoveryTest
from backupvault.restores import service as restores
from backupvault.restores.models import RestoreJob
from tests.integration.conftest import World
from tests.integration.helpers import sh, uniq

pytestmark = pytest.mark.integration


async def test_stale_running_restores_and_tests_are_failed(world: World) -> None:
    name = uniq("lost")
    path = f"/srv/{name}.db"
    sh(f'rm -f {path}; sqlite3 {path} "CREATE TABLE t(id integer); INSERT INTO t VALUES (1);"')
    conn = await world.connection(name, engine="sqlite", path=path)
    job = await world.new_job(f"job {name}", connection_id=conn["id"])
    run = await world.run_and_wait(job["id"])
    assert run["status"] == "succeeded", run["error"]

    c = world.container
    long_ago = datetime.now(UTC) - timedelta(
        seconds=max(c.settings.run_timeout_s, c.settings.recovery_timeout_s) + 3600
    )
    just_now = datetime.now(UTC)
    org, jid, rid = uuid.UUID(world.org_id), uuid.UUID(job["id"]), uuid.UUID(run["id"])
    async with c.db.sessionmaker() as session:
        base = {"org_id": org, "job_id": jid, "run_id": rid, "created_at": long_ago}
        stale_restore = RestoreJob(
            **base,
            status="running",
            started_at=long_ago,
            target_server_id=uuid.UUID(world.server_id),
        )
        live_restore = RestoreJob(
            **{**base, "created_at": just_now}, status="running", started_at=just_now,
            target_server_id=uuid.UUID(world.server_id),
        )  # fmt: skip
        stale_test = RecoveryTest(**base, status="running", started_at=long_ago)
        session.add_all([stale_restore, live_restore, stale_test])
        await session.commit()
        ids = (stale_restore.id, live_restore.id, stale_test.id)

    # Before the sweep the stale test blocks a new one for the same job.
    blocked = await world.operator.call("POST", f"/jobs/{job['id']}/recovery-test", json={})
    assert blocked.status_code == 409, blocked.text

    assert await restores.fail_lost(c) >= 1
    assert await recovery.fail_lost(c) >= 1

    async with c.db.sessionmaker() as session:
        stale_r = await session.get(RestoreJob, ids[0])
        live_r = await session.get(RestoreJob, ids[1])
        stale_t = await session.get(RecoveryTest, ids[2])
        assert stale_r and stale_r.status == "failed" and "lost" in (stale_r.error or "")
        assert stale_r.finished_at is not None
        assert live_r and live_r.status == "running", (
            "a restore that is still in time is left alone"
        )
        assert stale_t and stale_t.status == "error" and stale_t.finished_at is not None

    unblocked = await world.operator.call("POST", f"/jobs/{job['id']}/recovery-test", json={})
    assert unblocked.status_code in (200, 201, 202), unblocked.text

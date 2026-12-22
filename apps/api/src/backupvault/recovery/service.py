"""Automated recovery tests: restore a real backup into a throwaway target and check it.

A database backup is restored into a disposable container of the same engine and version
(or a temporary file for SQLite); a files backup into a temporary directory. The checks
compare tables and row counts against the fingerprint taken when the backup was made, run
the job's own read-only SQL checks, and compare every file by SHA-256. The result feeds the
Recovery Readiness Score: a backup that has never passed one is never shown as recoverable.
"""

from __future__ import annotations

import logging
import re
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from backupvault.agents import service as agents
from backupvault.audit.service import SYSTEM, record
from backupvault.core import metrics, queue
from backupvault.core.container import Container
from backupvault.core.errors import ConflictError, UnprocessableError
from backupvault.core.scope import OrgScope, ScopedRepository
from backupvault.jobs.models import BackupJob
from backupvault.notifications import service as notify
from backupvault.orgs.access import Member
from backupvault.recovery.models import RecoveryTest
from backupvault.recovery.schemas import RecoveryTestOut
from backupvault.resources.models import DbConnection
from backupvault.runs import refs
from backupvault.runs.models import LIVE_ARTIFACT_STATUSES, BackupArtifact, BackupRun, RunManifest
from backupvault.servers.models import Server

log = logging.getLogger("backupvault.recovery")


class TestRepository(ScopedRepository[RecoveryTest]):
    __test__ = False
    model = RecoveryTest
    noun = "Recovery test"


def to_out(t: RecoveryTest, job_name: str) -> RecoveryTestOut:
    return RecoveryTestOut(
        id=t.id,
        org_id=t.org_id,
        job_id=t.job_id,
        job_name=job_name,
        run_id=t.run_id,
        trigger=t.trigger,
        status=t.status,
        strength=t.strength,
        checks=t.checks,
        error=t.error,
        duration_ms=t.duration_ms,
        created_at=t.created_at,
        started_at=t.started_at,
        finished_at=t.finished_at,
    )


def image_for(engine: str, version: str) -> str | None:
    """The throwaway server's image: same engine and version as the source, so a restore
    that works in the test works in production."""
    m = re.match(r"(\d+)\.(\d+)(?:\.(\d+))?", version or "")
    if not m or engine == "sqlite":
        return None
    major, minor, patch = m.group(1), m.group(2), m.group(3)
    if engine == "postgresql":
        return f"postgres:{major}.{minor}-alpine"
    if engine == "mysql":
        return f"mysql:{major}.{minor}.{patch}" if patch else f"mysql:{major}.{minor}"
    return f"mariadb:{major}.{minor}.{patch}" if patch else f"mariadb:{major}.{minor}"


async def _newest_testable_run(session: AsyncSession, job_id: uuid.UUID) -> BackupRun | None:
    return await session.scalar(
        select(BackupRun)
        .join(BackupArtifact, BackupArtifact.run_id == BackupRun.id)
        .where(
            BackupRun.job_id == job_id,
            BackupRun.status.in_(("succeeded", "partial")),
            BackupArtifact.status.in_(LIVE_ARTIFACT_STATUSES),
        )
        .order_by(BackupRun.finished_at.desc())
        .limit(1)
    )


async def request_test(
    container: Container,
    session: AsyncSession,
    job: BackupJob,
    *,
    trigger: str,
    run_id: uuid.UUID | None,
    requested_by: uuid.UUID | None,
) -> RecoveryTest:
    active = await session.scalar(
        select(RecoveryTest.id)
        .where(RecoveryTest.job_id == job.id, RecoveryTest.status.in_(("queued", "running")))
        .limit(1)
    )
    if active is not None:
        raise ConflictError("A recovery test is already running for this job", code="test_active")
    run = (
        (await session.get(BackupRun, run_id))
        if run_id
        else await _newest_testable_run(session, job.id)
    )
    if run is None or run.job_id != job.id:
        raise UnprocessableError(
            "There is no stored backup of this job to test yet", code="no_backup"
        )
    test = RecoveryTest(
        id=uuid.uuid4(),
        org_id=job.org_id,
        job_id=job.id,
        run_id=run.id,
        trigger=trigger,
        status="queued",
        requested_by=requested_by,
        created_at=datetime.now(UTC),
    )
    session.add(test)
    await session.flush()
    await queue.wake(container.redis, queue.WORKER)
    return test


async def create_manual(
    container: Container,
    session: AsyncSession,
    m: Member,
    job_id: uuid.UUID,
    run_id: uuid.UUID | None,
) -> RecoveryTest:
    m.require("operator", "Running a recovery test")
    job = await session.scalar(
        select(BackupJob).where(BackupJob.org_id == m.org_id, BackupJob.id == job_id)
    )
    if job is None:
        raise UnprocessableError("Job not found", code="not_found")
    test = await request_test(
        container, session, job, trigger="manual", run_id=run_id, requested_by=m.user_id
    )
    record(
        session,
        m.actor,
        "recovery_test.requested",
        target_type="recovery_test",
        target_id=test.id,
        org_id=m.org_id,
        job_id=job.id,
        run=test.run_id,
    )
    await session.commit()
    return test


async def list_out(
    session: AsyncSession, m: Member, job_id: uuid.UUID | None, limit: int = 50
) -> list[RecoveryTestOut]:
    stmt = select(RecoveryTest).where(RecoveryTest.org_id == m.org_id)
    if job_id:
        stmt = stmt.where(RecoveryTest.job_id == job_id)
    rows = list(await session.scalars(stmt.order_by(RecoveryTest.created_at.desc()).limit(limit)))
    jobs = {
        j.id: j.name
        for j in await session.scalars(select(BackupJob).where(BackupJob.org_id == m.org_id))
    }
    return [to_out(t, jobs.get(t.job_id, "(deleted)")) for t in rows]


async def claim_next(container: Container) -> uuid.UUID | None:
    async with container.db.sessionmaker() as session:
        t = await session.scalar(
            select(RecoveryTest)
            .where(RecoveryTest.status == "queued")
            .order_by(RecoveryTest.created_at)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        if t is None:
            return None
        t.status, t.started_at = "running", datetime.now(UTC)
        await session.commit()
        return t.id


async def fail_lost(container: Container) -> int:
    """A test 'running' far longer than any test may take lost its worker. Mark it as an
    error, which also lifts the one-test-per-job block so the next test can start."""
    now = datetime.now(UTC)
    cutoff = now - timedelta(seconds=container.settings.recovery_timeout_s + 300)
    async with container.db.sessionmaker() as session:
        result = await session.execute(
            update(RecoveryTest)
            .where(RecoveryTest.status == "running", RecoveryTest.started_at < cutoff)
            .values(status="error", finished_at=now, error="The worker running this was lost")
        )
        await session.commit()
        return int(result.rowcount or 0)  # type: ignore[attr-defined]


async def execute(container: Container, tid: uuid.UUID) -> None:
    s = container.settings
    async with container.db.sessionmaker() as session:
        t = await session.get(RecoveryTest, tid)
        assert t is not None
        run = await session.get(BackupRun, t.run_id)
        job = await session.get(BackupJob, t.job_id)
        try:
            if run is None or job is None:
                raise UnprocessableError("The backup or its job no longer exists", code="gone")
            server = await session.get(Server, job.server_id)
            if server is None or server.status != "ready":
                raise UnprocessableError(
                    "The job's server is offline: a recovery test runs there", code="server_offline"
                )
            scope = OrgScope(t.org_id)
            fp = run.fingerprint or {}
            t.strength = "strict" if fp.get("stable", True) else "loose"
            if job.kind == "database":
                conn = await session.get(DbConnection, job.connection_id)
                assert conn is not None
                copy = await refs.pick_copy(session, run.id)
                secrets: dict[str, Any] = {
                    "kind": "database",
                    "engine": conn.engine,
                    "run_id": str(t.id),
                    "image": image_for(
                        conn.engine, str(fp.get("version") or conn.server_version or "")
                    ),
                    "artifact": await refs.artifact_ref(container, session, copy),
                    "expect": {"tables": fp.get("tables"), "stable": bool(fp.get("stable", False))},
                    "custom_checks": job.recovery_checks or [],
                }
                if conn.engine != "sqlite" and not secrets["image"]:
                    raise UnprocessableError(
                        "Cannot tell which database version to test against: run a backup first",
                        code="no_version",
                    )
            else:
                chain = await refs.chain_for(session, run)
                links = []
                for r in chain:
                    manifest = await session.get(RunManifest, r.id)
                    links.append(
                        {
                            "artifact": await refs.artifact_ref(
                                container, session, await refs.pick_copy(session, r.id)
                            ),
                            "deleted": manifest.deleted if manifest else [],
                        }
                    )
                final = await session.get(RunManifest, run.id)
                secrets = {
                    "kind": "files",
                    "chain": links,
                    "index": {"entries": final.entries if final else []},
                }
            job_server = job.server_id
            await session.commit()
        except Exception as exc:
            await _finish(container, tid, "error", [], str(exc), None)
            return
    try:
        res = await agents.run(
            container,
            scope,
            job_server,
            "recovery.test",
            {"test": str(tid), "kind": secrets["kind"]},
            secrets=secrets,
            timeout_s=s.recovery_timeout_s,
        )
    except Exception as exc:
        # A test left "running" would block every later test of this job (one at a time).
        await _finish(container, tid, "error", [], f"Could not start the test: {exc}", None)
        raise
    payload = res.result or {}
    if not res.ok:
        await _finish(container, tid, "error", [], res.error, None)
        return
    status = "passed" if payload.get("passed") else "failed"
    await _finish(
        container,
        tid,
        status,
        payload.get("checks") or [],
        payload.get("error"),
        payload.get("duration_ms"),
    )


async def _finish(
    container: Container,
    tid: uuid.UUID,
    status: str,
    checks: list[dict[str, Any]],
    error: str | None,
    ms: int | None,
) -> None:
    now = datetime.now(UTC)
    async with container.db.sessionmaker() as session:
        t = await session.get(RecoveryTest, tid)
        assert t is not None
        job = await session.get(BackupJob, t.job_id)
        t.status, t.checks, t.error, t.duration_ms, t.finished_at = (
            status,
            checks,
            (error or None),
            ms,
            now,
        )
        name = job.name if job else str(t.job_id)
        log.info("recovery test finished", extra={"outcome": status, "test": str(tid)})
        if status == "passed":
            # A passing test read every byte of the copy it used, so that copy is verified.
            copy = await refs.pick_copy(session, t.run_id)
            copy.status, copy.verified_at, copy.verify_error = "verified", now, None
            notify.emit(
                session,
                t.org_id,
                "recovery.passed",
                f"Recovery test of '{name}' passed",
                {"job": name, "checks": len(checks)},
            )
        else:
            failed = [c for c in checks if not c.get("ok")]
            notify.emit(
                session,
                t.org_id,
                "recovery.failed",
                f"Recovery test of '{name}' FAILED",
                {
                    "job": name,
                    "run": str(t.run_id),
                    "error": error,
                    "failed_checks": ", ".join(
                        f"{c.get('name')}: {c.get('detail')}" for c in failed
                    )[:500],
                },
            )
        record(
            session,
            SYSTEM,
            f"recovery_test.{status}",
            target_type="recovery_test",
            target_id=t.id,
            org_id=t.org_id,
            job_id=t.job_id,
            run=t.run_id,
        )
        await session.commit()
    metrics.RECOVERY_TESTS.labels(status).inc()


async def schedule_due(container: Container) -> int:
    """Queue a test for every job whose last passing test is older than its interval."""
    now = datetime.now(UTC)
    made = 0
    async with container.db.sessionmaker() as session:
        jobs = list(
            await session.scalars(
                select(BackupJob).where(
                    BackupJob.enabled.is_(True), BackupJob.recovery_test_every_days.is_not(None)
                )
            )
        )
        for job in jobs:
            last = await session.scalar(
                select(RecoveryTest.created_at)
                .where(RecoveryTest.job_id == job.id)
                .order_by(RecoveryTest.created_at.desc())
                .limit(1)
            )
            if last and now - last < timedelta(days=job.recovery_test_every_days or 1):
                continue
            try:
                await request_test(
                    container, session, job, trigger="schedule", run_id=None, requested_by=None
                )
                made += 1
            except (ConflictError, UnprocessableError):
                continue
        await session.commit()
    return made

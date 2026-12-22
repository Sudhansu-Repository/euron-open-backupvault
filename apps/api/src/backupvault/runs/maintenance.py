"""What keeps backups trustworthy after they are written: re-reading every artifact to prove
it is intact, repairing a copy that is missing or damaged from a healthy one, and carrying
out the deletions retention decided on. The worker calls each ``sweep_*`` on every tick."""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import and_, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from backupvault.agents import service as agents
from backupvault.audit.service import SYSTEM, record
from backupvault.core import metrics
from backupvault.core.container import Container
from backupvault.core.scope import OrgScope
from backupvault.destinations import service as dest_service
from backupvault.destinations.models import Destination
from backupvault.jobs.models import BackupJob, JobDestination
from backupvault.notifications import service as notify
from backupvault.runs import refs, retention
from backupvault.runs.models import LIVE_ARTIFACT_STATUSES, BackupArtifact, BackupRun

log = logging.getLogger("backupvault.maintenance")
MAX_REPAIRS = 12


async def _claim_for_verification(
    session: AsyncSession, now: datetime, interval_days: int, timeout_s: int
) -> BackupArtifact | None:
    """The next artifact due for verification, claimed so no other worker takes it too."""
    stale_claim = now - timedelta(seconds=timeout_s)
    reverify_before = now - timedelta(days=interval_days)
    candidate = await session.scalar(
        select(BackupArtifact)
        .join(BackupJob, BackupJob.id == BackupArtifact.job_id)
        .where(
            BackupArtifact.status.in_(LIVE_ARTIFACT_STATUSES),
            or_(
                BackupArtifact.verifying_since.is_(None),
                BackupArtifact.verifying_since < stale_claim,
            ),
            or_(
                BackupArtifact.verify_requested_at.is_not(None),
                and_(BackupArtifact.verified_at.is_(None), BackupJob.verify_after.is_(True)),
                and_(
                    BackupArtifact.status == "verified",
                    BackupArtifact.verified_at < reverify_before,
                ),
            ),
        )
        .order_by(BackupArtifact.verify_requested_at.asc().nulls_last(), BackupArtifact.created_at)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    if candidate is None:
        return None
    candidate.verifying_since, candidate.verify_requested_at = now, None
    await session.commit()
    return candidate


async def verify_artifact(container: Container, artifact_id: uuid.UUID) -> None:
    """Have an agent re-read the artifact: every chunk tag, the trailer and the stored
    checksum. A failure marks the copy corrupt (or missing) and alerts."""
    s = container.settings
    async with container.db.sessionmaker() as session:
        art = await session.get(BackupArtifact, artifact_id)
        assert art is not None
        run = await session.get(BackupRun, art.run_id)
        job = await session.get(BackupJob, art.job_id)
        dest = await session.get(Destination, art.destination_id)
        if run is None or job is None or dest is None:
            return
        server_id = await refs.pick_server(session, art.org_id, job.server_id, dest)
        if server_id is None:
            art.verifying_since = None
            await session.commit()
            return
        ref = await refs.artifact_ref(container, session, art)
        expected, org_id, job_name, dest_name = art.sha256, art.org_id, job.name, dest.name
        await session.commit()
    result = await agents.run(
        container,
        OrgScope(org_id),
        server_id,
        "artifact.verify",
        {"artifact": {"key": ref["key"], "destination": dest_name}},
        secrets={"artifact": ref, "expected_sha256": expected or ""},
        timeout_s=s.verify_timeout_s,
    )
    now = datetime.now(UTC)
    async with container.db.sessionmaker() as session:
        art = await session.get(BackupArtifact, artifact_id)
        assert art is not None
        art.verifying_since = None
        res = result.result or {}
        if not result.ok:
            # The agent could not run the check at all (offline, destination unreachable):
            # that says nothing about the artifact, so try again later.
            art.verify_requested_at = now + timedelta(minutes=15)
            await session.commit()
            return
        if res.get("intact"):
            art.status, art.verified_at, art.verify_error = "verified", now, None
            metrics.VERIFICATIONS.labels("intact").inc()
        else:
            missing = bool(res.get("missing"))
            art.status = "missing" if missing else "corrupt"
            art.verify_error = str(res.get("reason") or "failed verification")[:1000]
            log.warning("integrity failure", extra={"artifact": str(art.id), "status": art.status})
            metrics.VERIFICATIONS.labels("missing" if missing else "corrupt").inc()
            notify.emit(
                session,
                art.org_id,
                "integrity.failed",
                f"Backup copy of '{job_name}' failed verification",
                {
                    "job": job_name,
                    "destination": dest_name,
                    "run": str(art.run_id),
                    "reason": art.verify_error,
                },
            )
        record(
            session,
            SYSTEM,
            f"artifact.{art.status}",
            target_type="artifact",
            target_id=art.id,
            org_id=art.org_id,
            job_id=art.job_id,
            destination=dest_name,
        )
        if art.status == "verified":
            # A newly verified copy can free an older one: retention keeps the newest
            # verified backup, so it could not drop the previous one until now.
            await retention.apply(session, art.job_id, now, container.settings.delete_grace_s)
        await session.commit()


async def sweep_verification(container: Container, budget: int = 2) -> int:
    done = 0
    for _ in range(budget):
        async with container.db.sessionmaker() as session:
            art = await _claim_for_verification(
                session,
                datetime.now(UTC),
                container.settings.verify_interval_days,
                container.settings.verify_timeout_s,
            )
        if art is None:
            break
        try:
            await verify_artifact(container, art.id)
        except Exception:
            log.exception("verifying artifact %s", art.id)
            async with container.db.sessionmaker() as session:
                await session.execute(
                    update(BackupArtifact)
                    .where(BackupArtifact.id == art.id)
                    .values(verifying_since=None)
                )
                await session.commit()
        done += 1
    return done


async def repair_run(container: Container, run_id: uuid.UUID) -> bool:
    """Give every destination of the job a copy of this run, copying from a healthy one."""
    now = datetime.now(UTC)
    async with container.db.sessionmaker() as session:
        run = await session.get(BackupRun, run_id)
        job = await session.get(BackupJob, run.job_id) if run else None
        if run is None or job is None:
            return False
        dest_ids = [
            jd.destination_id
            for jd in await session.scalars(
                select(JobDestination).where(JobDestination.job_id == job.id)
            )
        ]
        arts = {
            a.destination_id: a
            for a in await session.scalars(
                select(BackupArtifact).where(BackupArtifact.run_id == run.id)
            )
        }
        sources = [a for a in arts.values() if a.status in LIVE_ARTIFACT_STATUSES]
        needy = [
            d
            for d in dest_ids
            if d not in arts or arts[d].status in ("failed", "missing", "corrupt")
        ]
        if not needy or not sources:
            return False
        source = sorted(sources, key=lambda a: a.status != "verified")[0]
        ready: list[tuple[uuid.UUID, dict[str, object], str, uuid.UUID, BackupArtifact | None]] = []
        src_ref = await refs.artifact_ref(container, session, source)
        for did in needy:
            existing = arts.get(did)
            if existing and existing.repair_attempts >= MAX_REPAIRS:
                continue
            if (
                existing
                and existing.last_repair_at
                and now
                < existing.last_repair_at
                + timedelta(
                    seconds=min(
                        container.settings.repair_backoff_s * 2**existing.repair_attempts, 3600
                    )
                )
            ):
                continue
            dest = await session.get(Destination, did)
            server_id = await refs.pick_server(session, run.org_id, job.server_id, dest)
            if dest is None or server_id is None:
                continue
            ready.append(
                (
                    did,
                    await dest_service.agent_spec(container, dest),
                    source.object_key,
                    server_id,
                    existing,
                )
            )
        org_id, job_name, run_key = run.org_id, job.name, source.object_key
        for _, _, _, _, existing in ready:
            if existing:
                existing.repair_attempts += 1
                existing.last_repair_at = now
        await session.commit()
    repaired = False
    for did, spec, _, server_id, _ in ready:
        result = await agents.run(
            container,
            OrgScope(org_id),
            server_id,
            "artifact.copy",
            {"run_id": str(run_id), "destination": str(did)},
            secrets={"source": src_ref, "target": {"dest": spec, "key": run_key}},
            timeout_s=3600,
        )
        async with container.db.sessionmaker() as session:
            run = await session.get(BackupRun, run_id)
            assert run is not None
            art = await session.scalar(
                select(BackupArtifact).where(
                    BackupArtifact.run_id == run_id, BackupArtifact.destination_id == did
                )
            )
            if art is None:
                art = BackupArtifact(
                    id=uuid.uuid4(),
                    org_id=run.org_id,
                    run_id=run_id,
                    job_id=run.job_id,
                    destination_id=did,
                    object_key=run_key,
                    kind=source.kind,
                    status="failed",
                    created_at=datetime.now(UTC),
                )
                session.add(art)
            if result.ok and (result.result or {}).get("copied"):
                art.status, art.error = "available", None
                art.size_bytes, art.sha256 = (
                    (result.result or {}).get("size"),
                    (result.result or {}).get("sha256"),
                )
                art.verified_at, art.verify_error = None, None
                art.verify_requested_at = datetime.now(UTC)
                repaired = True
                record(
                    session,
                    SYSTEM,
                    "artifact.repaired",
                    target_type="artifact",
                    target_id=art.id,
                    org_id=run.org_id,
                    job_id=run.job_id,
                    destination=str(did),
                )
            else:
                art.error = (result.error or "the copy failed")[:1000]
            await session.commit()
    async with container.db.sessionmaker() as session:
        run = await session.get(BackupRun, run_id)
        assert run is not None
        arts_now = list(
            await session.scalars(select(BackupArtifact).where(BackupArtifact.run_id == run_id))
        )
        covered = {a.destination_id for a in arts_now if a.status in LIVE_ARTIFACT_STATUSES}
        if run.status == "partial" and covered >= set(dest_ids):
            run.status, run.error = "succeeded", None
        await session.commit()
    del job_name
    return repaired


async def sweep_repairs(container: Container, budget: int = 2) -> int:
    async with container.db.sessionmaker() as session:
        rows = list(
            await session.scalars(
                select(BackupRun.id)
                .join(BackupArtifact, BackupArtifact.run_id == BackupRun.id)
                .where(
                    BackupRun.status.in_(("partial", "succeeded")),
                    BackupArtifact.status.in_(("failed", "missing", "corrupt")),
                    BackupArtifact.repair_attempts < MAX_REPAIRS,
                )
                .distinct()
                .limit(budget * 4)
            )
        )
    done = 0
    for run_id in rows[:budget]:
        try:
            if await repair_run(container, run_id):
                done += 1
        except Exception:
            log.exception("repairing run %s", run_id)
    return done


async def delete_copy(container: Container, art: BackupArtifact) -> bool:
    """Remove one stored copy through an agent and mark it deleted. False when it could not
    be done now (no reachable agent, or the destination refused); the copy stays 'deleting'
    with the reason in ``error`` and the sweep tries again."""
    async with container.db.sessionmaker() as session:
        dest = await session.get(Destination, art.destination_id)
        job = await session.get(BackupJob, art.job_id)
        server_id = await refs.pick_server(
            session, art.org_id, job.server_id if job else None, dest
        )
        spec = await dest_service.agent_spec(container, dest) if dest else None
    if dest is None or spec is None or server_id is None:
        return False
    result = await agents.run(
        container,
        OrgScope(art.org_id),
        server_id,
        "artifact.delete",
        {"artifact": str(art.id)},
        secrets={"dest": spec, "key": art.object_key},
        timeout_s=300,
    )
    async with container.db.sessionmaker() as session:
        current = await session.get(BackupArtifact, art.id)
        assert current is not None
        if not result.ok:
            current.error = (result.error or "delete failed")[:500]
            metrics.RETENTION_DELETES.labels("failed").inc()
            await session.commit()
            return False
        current.status, current.error = "deleted", None
        metrics.RETENTION_DELETES.labels("deleted").inc()
        record(
            session,
            SYSTEM,
            "artifact.deleted",
            target_type="artifact",
            target_id=current.id,
            org_id=current.org_id,
            job_id=current.job_id,
            destination=dest.name,
        )
        await session.commit()
        return True


async def sweep_deletions(container: Container, budget: int = 5) -> int:
    """Carry out retention's and operators' deletions through an agent."""
    now = datetime.now(UTC)
    async with container.db.sessionmaker() as session:
        arts = list(
            await session.scalars(
                select(BackupArtifact)
                .where(
                    BackupArtifact.status == "deleting",
                    or_(BackupArtifact.delete_after.is_(None), BackupArtifact.delete_after <= now),
                )
                .order_by(BackupArtifact.created_at)
                .limit(budget)
            )
        )
    done = 0
    for art in arts:
        done += int(await delete_copy(container, art))
    return done

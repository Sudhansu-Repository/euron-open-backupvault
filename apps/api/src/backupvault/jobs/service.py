"""Backup jobs: what is protected, where copies go, when it runs and how long it is kept."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from backupvault.audit.service import record
from backupvault.core.container import Container
from backupvault.core.errors import ConflictError, UnprocessableError
from backupvault.core.scope import ScopedRepository
from backupvault.destinations.models import Destination
from backupvault.jobs.models import BackupJob, JobDestination
from backupvault.jobs.schedule import next_run
from backupvault.jobs.schemas import (
    ComponentOut,
    DestinationRef,
    JobCreate,
    JobOut,
    JobUpdate,
    ReadinessOut,
    Schedule,
)
from backupvault.keys.models import EncryptionKey
from backupvault.orgs.access import Member
from backupvault.policies.models import RetentionPolicy
from backupvault.recovery import readiness as rd
from backupvault.resources.models import DbConnection, FileSource
from backupvault.runs import maintenance
from backupvault.runs.models import LIVE_ARTIFACT_STATUSES, BackupArtifact, BackupRun
from backupvault.servers.models import Server


class JobRepository(ScopedRepository[BackupJob]):
    model = BackupJob
    noun = "Backup job"


async def _require_all(
    session: AsyncSession, m: Member, model: Any, ids: list[uuid.UUID], what: str
) -> dict[uuid.UUID, Any]:
    rows = {
        r.id: r
        for r in await session.scalars(
            select(model).where(model.org_id == m.org_id, model.id.in_(ids))
        )
    }
    if len(rows) != len(set(ids)):
        raise UnprocessableError(f"{what} not found in this organization", code="not_found")
    return rows


async def _set_destinations(
    session: AsyncSession, m: Member, job: BackupJob, ids: list[uuid.UUID]
) -> None:
    await _require_all(session, m, Destination, ids, "A destination")
    await session.execute(delete(JobDestination).where(JobDestination.job_id == job.id))
    for pos, did in enumerate(ids):
        session.add(
            JobDestination(job_id=job.id, destination_id=did, org_id=m.org_id, position=pos)
        )


def schedule_of(job: BackupJob) -> Schedule:
    return Schedule(
        kind=job.schedule_kind,
        every_s=job.schedule_every_s,
        cron=job.schedule_cron,
        window_start=job.window_start,
        window_end=job.window_end,
    )


def _apply_schedule(job: BackupJob, s: Schedule) -> None:
    job.schedule_kind, job.schedule_every_s, job.schedule_cron = s.kind, s.every_s, s.cron
    job.window_start, job.window_end = s.window_start, s.window_end
    job.next_run_at = (
        next_run(s.kind, s.every_s, s.cron, datetime.now(UTC), s.window_start, s.window_end)
        if job.enabled
        else None
    )


async def create(
    container: Container, session: AsyncSession, m: Member, body: JobCreate
) -> BackupJob:
    m.require("operator", "Creating a backup job")
    repo = JobRepository(session, m.scope)
    if await repo.all(BackupJob.name == body.name):
        raise ConflictError("A job with this name already exists", code="name_taken")
    key = (await _require_all(session, m, EncryptionKey, [body.key_id], "The key"))[body.key_id]
    if key.status != "active":
        raise UnprocessableError(
            "That key was rotated: choose its newest version", code="key_retired"
        )
    if body.policy_id:
        await _require_all(session, m, RetentionPolicy, [body.policy_id], "The policy")
    if body.connection_id:
        res = (
            await _require_all(session, m, DbConnection, [body.connection_id], "The connection")
        )[body.connection_id]
        kind = "database"
    else:
        assert body.source_id is not None
        res = (await _require_all(session, m, FileSource, [body.source_id], "The source"))[
            body.source_id
        ]
        kind = "files"
    job = BackupJob(
        id=uuid.uuid4(),
        name=body.name,
        kind=kind,
        server_id=res.server_id,
        connection_id=body.connection_id,
        source_id=body.source_id,
        key_id=body.key_id,
        policy_id=body.policy_id,
        enabled=body.enabled,
        mode=body.mode,
        full_every=body.full_every,
        compression_level=body.compression_level,
        bandwidth_kbps=body.bandwidth_kbps,
        priority=body.priority,
        retry_max=body.retry_max,
        verify_after=body.verify_after,
        recovery_test_every_days=body.recovery_test_every_days,
        recovery_checks=[c.model_dump() for c in body.recovery_checks],
        created_by=m.user_id,
    )
    _apply_schedule(job, body.schedule)
    repo.add(job)
    await session.flush()
    await _set_destinations(session, m, job, body.destination_ids)
    record(
        session,
        m.actor,
        "job.created",
        target_type="job",
        target_id=job.id,
        org_id=m.org_id,
        job_id=job.id,
        name=job.name,
        kind=job.kind,
    )
    await session.commit()
    return job


async def update(session: AsyncSession, m: Member, jid: uuid.UUID, body: JobUpdate) -> None:
    m.require("operator", "Editing a backup job")
    job = await JobRepository(session, m.scope).require(jid)
    changed: list[str] = []
    simple = (
        "name",
        "enabled",
        "mode",
        "full_every",
        "compression_level",
        "bandwidth_kbps",
        "priority",
        "retry_max",
        "verify_after",
    )
    for f in simple:
        v = getattr(body, f)
        if v is not None and v != getattr(job, f):
            setattr(job, f, v)
            changed.append(f)
    if body.mode == "incremental" and job.kind != "files":
        raise UnprocessableError("Incremental backups apply to file sources", code="bad_mode")
    if body.key_id and body.key_id != job.key_id:
        key = (await _require_all(session, m, EncryptionKey, [body.key_id], "The key"))[body.key_id]
        if key.status != "active":
            raise UnprocessableError(
                "That key was rotated: choose its newest version", code="key_retired"
            )
        job.key_id = body.key_id
        changed.append("key")
    if body.clear_policy:
        job.policy_id = None
        changed.append("policy")
    elif body.policy_id is not None:
        await _require_all(session, m, RetentionPolicy, [body.policy_id], "The policy")
        job.policy_id = body.policy_id
        changed.append("policy")
    if body.clear_recovery_test:
        job.recovery_test_every_days = None
        changed.append("recovery_test")
    elif body.recovery_test_every_days is not None:
        job.recovery_test_every_days = body.recovery_test_every_days
        changed.append("recovery_test")
    if body.recovery_checks is not None:
        job.recovery_checks = [c.model_dump() for c in body.recovery_checks]
        changed.append("recovery_checks")
    if body.destination_ids is not None:
        await _set_destinations(session, m, job, body.destination_ids)
        changed.append("destinations")
    if body.schedule is not None:
        _apply_schedule(job, body.schedule)
        changed.append("schedule")
    elif body.enabled is not None:
        _apply_schedule(job, schedule_of(job))
    record(
        session,
        m.actor,
        "job.updated",
        target_type="job",
        target_id=job.id,
        org_id=m.org_id,
        job_id=job.id,
        fields=changed,
    )
    await session.commit()


STORED_COPY_STATUSES = (*LIVE_ARTIFACT_STATUSES, "deleting", "corrupt", "missing")


async def delete_job(
    container: Container,
    session: AsyncSession,
    m: Member,
    jid: uuid.UUID,
    *,
    delete_backups: bool = False,
) -> None:
    """Delete a job. Its backups live at the destinations and are only catalogued here, so
    deleting the job without them would strand encrypted objects nobody can list or prune.
    The job is therefore refused while any stored copy remains, unless the caller asks to
    delete the backups too: that removes every copy through an agent first (protected
    backups block it, and a copy that cannot be removed now aborts the delete)."""
    m.require("operator", "Deleting a backup job")
    repo = JobRepository(session, m.scope)
    job = await repo.require(jid)
    live = await session.scalar(
        select(BackupRun.id)
        .where(BackupRun.job_id == jid, BackupRun.status.in_(("queued", "running")))
        .limit(1)
    )
    if live:
        raise ConflictError("A run is in progress for this job", code="run_active")
    copies = list(
        await session.scalars(
            select(BackupArtifact).where(
                BackupArtifact.job_id == jid, BackupArtifact.status.in_(STORED_COPY_STATUSES)
            )
        )
    )
    if copies and not delete_backups:
        raise ConflictError(
            f"This job still has {len(copies)} stored backup cop"
            f"{'y' if len(copies) == 1 else 'ies'}. Deleting the job without them would leave "
            "encrypted data at your destinations that BackupVault could no longer list or "
            "prune. Choose to delete the backups as well.",
            code="job_has_backups",
        )
    if copies:
        protected = await session.scalar(
            select(BackupRun.id)
            .where(BackupRun.job_id == jid, BackupRun.protected.is_(True))
            .limit(1)
        )
        if protected:
            raise ConflictError(
                "This job has a protected backup: remove its protection first",
                code="protected",
            )
        await session.commit()
        for art in copies:
            if not await maintenance.delete_copy(container, art):
                raise ConflictError(
                    "A stored backup copy could not be removed from its destination right now, "
                    "so the job was kept. Check the destination and try again.",
                    code="delete_incomplete",
                )
        job = await repo.require(jid)
    record(
        session,
        m.actor,
        "job.deleted",
        target_type="job",
        target_id=job.id,
        org_id=m.org_id,
        name=job.name,
        deleted_backups=len(copies) if delete_backups else 0,
    )
    await repo.delete(job)
    await session.commit()


async def outs(
    container: Container, session: AsyncSession, m: Member, jobs: list[BackupJob]
) -> list[JobOut]:
    if not jobs:
        return []
    ids = [j.id for j in jobs]
    servers = {
        s.id: s for s in await session.scalars(select(Server).where(Server.org_id == m.org_id))
    }
    conns = {
        c.id: c
        for c in await session.scalars(select(DbConnection).where(DbConnection.org_id == m.org_id))
    }
    srcs = {
        s.id: s
        for s in await session.scalars(select(FileSource).where(FileSource.org_id == m.org_id))
    }
    keys = {
        k.id: k
        for k in await session.scalars(
            select(EncryptionKey).where(EncryptionKey.org_id == m.org_id)
        )
    }
    pols = {
        p.id: p
        for p in await session.scalars(
            select(RetentionPolicy).where(RetentionPolicy.org_id == m.org_id)
        )
    }
    dests = {
        d.id: d
        for d in await session.scalars(select(Destination).where(Destination.org_id == m.org_id))
    }
    links: dict[uuid.UUID, list[uuid.UUID]] = {}
    for jd in await session.scalars(
        select(JobDestination)
        .where(JobDestination.job_id.in_(ids))
        .order_by(JobDestination.position)
    ):
        links.setdefault(jd.job_id, []).append(jd.destination_id)
    last: dict[uuid.UUID, BackupRun] = {}
    for run in await session.scalars(
        select(BackupRun)
        .where(BackupRun.job_id.in_(ids))
        .order_by(BackupRun.job_id, BackupRun.created_at.desc())
        .distinct(BackupRun.job_id)
    ):
        last[run.job_id] = run
    active = {
        r.job_id: r.id
        for r in await session.scalars(
            select(BackupRun).where(
                BackupRun.job_id.in_(ids), BackupRun.status.in_(("queued", "running"))
            )
        )
    }
    ready = await rd.compute(session, m.org_id, jobs, container.settings.recovery_fresh_days)
    result = []
    for j in jobs:
        r = ready[j.id]
        res = conns.get(j.connection_id) if j.connection_id else srcs.get(j.source_id)  # type: ignore[arg-type]
        key = keys[j.key_id]
        pol = pols.get(j.policy_id) if j.policy_id else None
        srv = servers.get(j.server_id)
        result.append(
            JobOut(
                id=j.id,
                org_id=j.org_id,
                name=j.name,
                kind=j.kind,
                server_id=j.server_id,
                server_name=srv.name if srv else "?",
                server_status=srv.status if srv else "offline",
                resource_id=res.id if res else j.id,
                resource_name=res.name if res else "?",
                resource_engine=getattr(res, "engine", None),
                destinations=[
                    DestinationRef(id=d.id, name=d.name, kind=d.kind, status=d.status)
                    for did in links.get(j.id, [])
                    if (d := dests.get(did))
                ],
                key_id=key.id,
                key_name=key.name,
                key_version=key.version,
                policy_id=j.policy_id,
                policy_name=pol.name if pol else None,
                enabled=j.enabled,
                schedule=schedule_of(j),
                next_run_at=j.next_run_at,
                last_run_at=j.last_run_at,
                mode=j.mode,
                full_every=j.full_every,
                compression_level=j.compression_level,
                bandwidth_kbps=j.bandwidth_kbps,
                priority=j.priority,
                retry_max=j.retry_max,
                verify_after=j.verify_after,
                recovery_test_every_days=j.recovery_test_every_days,
                recovery_checks=j.recovery_checks or [],
                last_status=last[j.id].status if j.id in last else None,
                active_run_id=active.get(j.id),
                readiness=ReadinessOut(
                    score=r.score,
                    level=r.level,
                    headline=r.headline,
                    never_tested=r.never_tested,
                    last_backup_at=r.last_backup_at,
                    last_pass_at=r.last_pass_at,
                    components=[ComponentOut(**c.__dict__) for c in r.components],
                ),
                created_at=j.created_at,
            )
        )
    return result


async def list_out(container: Container, session: AsyncSession, m: Member) -> list[JobOut]:
    jobs = await JobRepository(session, m.scope).all(order_by=[BackupJob.name])
    return await outs(container, session, m, jobs)


async def get_out(container: Container, session: AsyncSession, m: Member, jid: uuid.UUID) -> JobOut:
    job = await JobRepository(session, m.scope).require(jid)
    return (await outs(container, session, m, [job]))[0]

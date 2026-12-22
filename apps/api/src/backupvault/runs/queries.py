"""Read models for runs and their artifacts."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from backupvault.core.schemas import Page, decode_cursor, encode_cursor
from backupvault.destinations.models import Destination
from backupvault.jobs.models import BackupJob
from backupvault.orgs.access import Member
from backupvault.runs.models import LIVE_ARTIFACT_STATUSES, BackupArtifact, BackupRun
from backupvault.runs.schemas import ArtifactOut, RunDetail, RunOut


async def _artifacts(
    session: AsyncSession, run_ids: list[uuid.UUID]
) -> dict[uuid.UUID, list[ArtifactOut]]:
    if not run_ids:
        return {}
    rows = (
        await session.execute(
            select(BackupArtifact, Destination.name, Destination.kind)
            .join(Destination, Destination.id == BackupArtifact.destination_id)
            .where(BackupArtifact.run_id.in_(run_ids), BackupArtifact.status != "deleted")
            .order_by(Destination.name)
        )
    ).tuples()
    out: dict[uuid.UUID, list[ArtifactOut]] = {}
    for a, dname, dkind in rows:
        out.setdefault(a.run_id, []).append(
            ArtifactOut(
                id=a.id,
                destination_id=a.destination_id,
                destination_name=dname,
                destination_kind=dkind,
                status=a.status,
                size_bytes=a.size_bytes,
                sha256=a.sha256,
                object_key=a.object_key,
                verified_at=a.verified_at,
                verify_error=a.verify_error,
                error=a.error,
            )
        )
    return out


def _run_out(r: BackupRun, job: BackupJob | None, arts: list[ArtifactOut]) -> RunOut:
    duration = None
    if r.started_at and r.finished_at:
        duration = int((r.finished_at - r.started_at).total_seconds() * 1000)
    return RunOut(
        id=r.id,
        org_id=r.org_id,
        job_id=r.job_id,
        job_name=job.name if job else "(deleted)",
        job_kind=job.kind if job else "",
        trigger=r.trigger,
        status=r.status,
        attempt=r.attempt,
        created_at=r.created_at,
        started_at=r.started_at,
        finished_at=r.finished_at,
        duration_ms=duration,
        error=r.error,
        source_bytes=r.source_bytes,
        stored_bytes=r.stored_bytes,
        stats=r.stats or {},
        base_run_id=r.base_run_id,
        protected=r.protected,
        artifacts=arts,
        restorable=any(a.status in LIVE_ARTIFACT_STATUSES for a in arts),
    )


async def list_page(
    session: AsyncSession,
    m: Member,
    *,
    job_id: uuid.UUID | None,
    status: str | None,
    cursor: str | None,
    limit: int,
) -> Page[RunOut]:
    stmt = select(BackupRun).where(BackupRun.org_id == m.org_id)
    if job_id:
        stmt = stmt.where(BackupRun.job_id == job_id)
    if status:
        stmt = stmt.where(BackupRun.status == status)
    raw = decode_cursor(cursor)
    if raw and "|" in raw:
        ts, rid = raw.split("|", 1)
        at = datetime.fromisoformat(ts)
        stmt = stmt.where(
            or_(
                BackupRun.created_at < at,
                and_(BackupRun.created_at == at, BackupRun.id < uuid.UUID(rid)),
            )
        )
    rows = list(
        await session.scalars(
            stmt.order_by(BackupRun.created_at.desc(), BackupRun.id.desc()).limit(limit + 1)
        )
    )
    more = len(rows) > limit
    rows = rows[:limit]
    jobs = {
        j.id: j
        for j in await session.scalars(
            select(BackupJob).where(BackupJob.id.in_({r.job_id for r in rows}))
        )
    }
    arts = await _artifacts(session, [r.id for r in rows])
    items = [_run_out(r, jobs.get(r.job_id), arts.get(r.id, [])) for r in rows]
    nxt = (
        encode_cursor(f"{rows[-1].created_at.isoformat()}|{rows[-1].id}") if more and rows else None
    )
    return Page[RunOut](items=items, next_cursor=nxt)


async def get_detail(session: AsyncSession, m: Member, run_id: uuid.UUID) -> RunDetail:
    r = await session.scalar(
        select(BackupRun).where(BackupRun.org_id == m.org_id, BackupRun.id == run_id)
    )
    if r is None:
        from backupvault.core.errors import NotFoundError

        raise NotFoundError("Backup run not found")
    job = await session.get(BackupJob, r.job_id)
    arts = await _artifacts(session, [r.id])
    base = _run_out(r, job, arts.get(r.id, []))
    return RunDetail(**base.model_dump(), log=r.log_excerpt, fingerprint=r.fingerprint)

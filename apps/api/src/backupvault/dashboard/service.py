"""The overview. Counts, readiness per resource, a 14-day series and recent activity, cached
for a few seconds per organization: repeated dashboard loads cost one Redis read."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import orjson
from sqlalchemy import Date, case, cast, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from backupvault.core.container import Container
from backupvault.core.kv import cache_get, cache_set
from backupvault.dashboard.schemas import (
    Activity,
    DayPoint,
    LastSuccess,
    NextRun,
    OverviewOut,
    ReadinessRow,
)
from backupvault.destinations.models import Destination
from backupvault.jobs.models import BackupJob
from backupvault.orgs.access import Member
from backupvault.recovery import readiness as rd
from backupvault.recovery.models import RecoveryTest
from backupvault.resources.models import DbConnection, FileSource
from backupvault.restores.models import RestoreJob
from backupvault.runs.models import LIVE_ARTIFACT_STATUSES, BackupArtifact, BackupRun
from backupvault.servers.models import Server

LEVEL_ORDER = ("recoverable", "partial", "unproven", "at_risk", "unprotected")


def cache_key(org_id: object) -> str:
    return f"overview:{org_id}"


async def overview(container: Container, session: AsyncSession, m: Member) -> OverviewOut:
    s = container.settings
    key = cache_key(m.org_id)
    if s.dashboard_cache_ttl_s:
        hit = await cache_get(container.kv, key, "overview")
        if hit is not None:
            return OverviewOut.model_validate(orjson.loads(hit))
    out = await _compute(container, session, m)
    if s.dashboard_cache_ttl_s:
        await cache_set(
            container.kv,
            key,
            orjson.dumps(out.model_dump(mode="json")),
            s.dashboard_cache_ttl_s,
            "overview",
        )
    return out


async def _count(session: AsyncSession, model: Any, org_id: object, *where: Any) -> int:
    return int(
        await session.scalar(
            select(func.count()).select_from(model).where(model.org_id == org_id, *where)
        )
        or 0
    )


async def _compute(container: Container, session: AsyncSession, m: Member) -> OverviewOut:
    org = m.org_id
    now = datetime.now(UTC)
    since = now - timedelta(days=30)
    jobs = list(
        await session.scalars(
            select(BackupJob).where(BackupJob.org_id == org).order_by(BackupJob.name)
        )
    )
    ready = await rd.compute(session, org, jobs, container.settings.recovery_fresh_days)

    ok, bad = (
        await session.execute(
            select(
                func.count().filter(BackupRun.status.in_(("succeeded", "partial"))),
                func.count().filter(BackupRun.status == "failed"),
            ).where(BackupRun.org_id == org, BackupRun.created_at >= since)
        )
    ).one()
    storage, copies = (
        await session.execute(
            select(func.coalesce(func.sum(BackupArtifact.size_bytes), 0), func.count()).where(
                BackupArtifact.org_id == org, BackupArtifact.status.in_(LIVE_ARTIFACT_STATUSES)
            )
        )
    ).one()
    last = (
        await session.execute(
            select(BackupRun.job_id, BackupRun.finished_at)
            .where(BackupRun.org_id == org, BackupRun.status.in_(("succeeded", "partial")))
            .order_by(BackupRun.finished_at.desc())
            .limit(1)
        )
    ).first()
    names = {j.id: j.name for j in jobs}
    upcoming = sorted((j for j in jobs if j.enabled and j.next_run_at), key=lambda j: j.next_run_at)  # type: ignore[arg-type,return-value]

    day = cast(BackupRun.created_at, Date)
    start = (now - timedelta(days=13)).date()
    by_day = {
        d: (int(a or 0), int(b or 0))
        for d, a, b in (
            await session.execute(
                select(
                    day,
                    func.sum(case((BackupRun.status.in_(("succeeded", "partial")), 1), else_=0)),
                    func.sum(case((BackupRun.status == "failed", 1), else_=0)),
                )
                .where(
                    BackupRun.org_id == org,
                    BackupRun.created_at >= datetime.combine(start, datetime.min.time(), UTC),
                )
                .group_by(day)
            )
        ).tuples()
    }
    series = [
        DayPoint(
            day=start + timedelta(days=i),
            succeeded=by_day.get(start + timedelta(days=i), (0, 0))[0],
            failed=by_day.get(start + timedelta(days=i), (0, 0))[1],
        )
        for i in range(14)
    ]

    activity: list[Activity] = []
    for r in await session.scalars(
        select(BackupRun)
        .where(BackupRun.org_id == org)
        .order_by(BackupRun.created_at.desc())
        .limit(8)
    ):
        activity.append(
            Activity(
                kind="backup",
                at=r.finished_at or r.created_at,
                title=f"Backup of {names.get(r.job_id, '?')}",
                status=r.status,
                ref_id=r.id,
                job_id=r.job_id,
            )
        )
    for t in await session.scalars(
        select(RecoveryTest)
        .where(RecoveryTest.org_id == org)
        .order_by(RecoveryTest.created_at.desc())
        .limit(5)
    ):
        activity.append(
            Activity(
                kind="recovery_test",
                at=t.finished_at or t.created_at,
                title=f"Recovery test of {names.get(t.job_id, '?')}",
                status=t.status,
                ref_id=t.id,
                job_id=t.job_id,
            )
        )
    for x in await session.scalars(
        select(RestoreJob)
        .where(RestoreJob.org_id == org)
        .order_by(RestoreJob.created_at.desc())
        .limit(5)
    ):
        activity.append(
            Activity(
                kind="restore",
                at=x.finished_at or x.created_at,
                title=f"Restore of {names.get(x.job_id, '?')}",
                status=x.status,
                ref_id=x.id,
                job_id=x.job_id,
            )
        )
    activity.sort(key=lambda a: a.at, reverse=True)

    levels = dict.fromkeys(LEVEL_ORDER, 0)
    for item in ready.values():
        levels[item.level] += 1
    rows = [
        ReadinessRow(
            job_id=j.id,
            job_name=j.name,
            kind=j.kind,
            score=ready[j.id].score,
            level=ready[j.id].level,
            headline=ready[j.id].headline,
        )
        for j in jobs
    ]
    rows.sort(key=lambda r: (LEVEL_ORDER.index(r.level) * -1, r.score))
    alerts: list[dict[str, object]] = []
    for d in await session.scalars(
        select(Destination).where(Destination.org_id == org, Destination.status == "error")
    ):
        alerts.append(
            {
                "kind": "destination",
                "title": f"Destination '{d.name}' is unreachable",
                "detail": d.status_detail,
            }
        )
    for sv in await session.scalars(
        select(Server).where(Server.org_id == org, Server.status == "offline")
    ):
        alerts.append(
            {
                "kind": "server",
                "title": f"Server '{sv.name}' is offline",
                "detail": sv.status_detail,
            }
        )
    for d in await session.scalars(
        select(Destination).where(
            Destination.org_id == org,
            Destination.free_bytes.is_not(None),
            Destination.free_bytes < container.settings.capacity_warn_free_bytes,
        )
    ):
        alerts.append(
            {
                "kind": "capacity",
                "title": f"Destination '{d.name}' is nearly full",
                "detail": f"{d.free_bytes} bytes free",
            }
        )
    for row in rows:
        if row.level in ("at_risk",):
            alerts.append(
                {
                    "kind": "readiness",
                    "title": f"'{row.job_name}' is at risk",
                    "detail": row.headline,
                }
            )
    scores = [r.score for r in rows]
    return OverviewOut(
        servers_total=await _count(session, Server, org),
        servers_online=await _count(session, Server, org, Server.status == "ready"),
        databases=await _count(session, DbConnection, org),
        file_sources=await _count(session, FileSource, org),
        jobs=len(jobs),
        jobs_enabled=sum(1 for j in jobs if j.enabled),
        backups_succeeded_30d=int(ok or 0),
        backups_failed_30d=int(bad or 0),
        storage_bytes=int(storage or 0),
        copies=int(copies or 0),
        last_success=LastSuccess(job_id=last[0], job_name=names.get(last[0], "?"), at=last[1])
        if last and last[1]
        else None,
        next_run=NextRun(
            job_id=upcoming[0].id, job_name=upcoming[0].name, at=upcoming[0].next_run_at
        )
        if upcoming
        else None,
        readiness_levels=levels,
        readiness_average=round(sum(scores) / len(scores)) if scores else None,
        readiness=rows,
        series=series,
        activity=activity[:10],
        alerts=alerts[:10],
    )

"""The Recovery Readiness Score.

A green "backup succeeded" light says nothing about whether the data can be recovered, so
readiness is computed from evidence, per protected resource (one backup job):

* a recent, **verified** backup                          35 points
* a second copy at another destination                   10
* a recovery key whose custody was proven                20
* a restore path that works (agent online, destination ok) 15
* a recent **successful recovery test**                  20

``level`` is what to show a person. The rule that matters: a backup that was never
test-restored is at best ``unproven`` and its score is capped at 69, whatever else is green.
Only a recent passing recovery test plus a proven recovery key and a recent verified backup
makes a resource ``recoverable``.

``evaluate`` is a pure function over plain values, so every rule is unit tested without a
database; ``compute`` gathers the evidence.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from croniter import croniter
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backupvault.destinations.models import Destination
from backupvault.jobs.models import BackupJob
from backupvault.keys.models import EncryptionKey
from backupvault.recovery.models import RecoveryTest
from backupvault.runs.models import LIVE_ARTIFACT_STATUSES, BackupArtifact, BackupRun
from backupvault.servers.models import Server

DEFAULT_INTERVAL_S = 7 * 86_400
UNPROVEN_CAP = 69


@dataclass
class Component:
    key: str
    label: str
    points: int
    max_points: int
    ok: bool | None
    detail: str


@dataclass
class Evidence:
    """Everything the score needs, as plain values."""

    now: datetime
    interval_s: int
    fresh_days: int
    last_backup_at: datetime | None = None
    last_backup_verified: bool = False
    corrupt_copies: int = 0
    live_copies: int = 0
    configured_destinations: int = 1
    key_exported: bool = False
    key_verified: bool = False
    server_online: bool = False
    healthy_destinations: int = 0
    last_test_at: datetime | None = None
    last_test_passed: bool | None = None
    last_pass_at: datetime | None = None


@dataclass
class Readiness:
    score: int
    level: str
    headline: str
    components: list[Component] = field(default_factory=list)
    last_backup_at: datetime | None = None
    last_pass_at: datetime | None = None
    never_tested: bool = True


def _linear(age_s: float, full_s: float, zero_s: float) -> float:
    if age_s <= full_s:
        return 1.0
    if age_s >= zero_s:
        return 0.0
    return 1.0 - (age_s - full_s) / (zero_s - full_s)


def evaluate(e: Evidence) -> Readiness:
    comps: list[Component] = []

    # 1. A recent verified backup.
    if e.last_backup_at is None:
        comps.append(
            Component("backup", "Recent verified backup", 0, 35, False, "No successful backup yet")
        )
    else:
        age = (e.now - e.last_backup_at).total_seconds()
        frac = _linear(age, 1.5 * e.interval_s, 4 * e.interval_s)
        pts = round(35 * frac * (1.0 if e.last_backup_verified else 0.6))
        detail = f"Last backup {_ago(age)} ago, " + (
            "verified" if e.last_backup_verified else "not verified yet"
        )
        if frac < 1.0:
            detail += " (older than the schedule expects)"
        comps.append(Component("backup", "Recent verified backup", pts, 35, pts >= 28, detail))

    # 2. Redundancy.
    if e.live_copies >= 2:
        comps.append(
            Component(
                "redundancy", "A second copy elsewhere", 10, 10, True, f"{e.live_copies} copies"
            )
        )
    elif e.live_copies == 1:
        want = (
            "only one destination is configured"
            if e.configured_destinations < 2
            else "a copy is missing and will be repaired"
        )
        comps.append(
            Component("redundancy", "A second copy elsewhere", 5, 10, False, f"One copy: {want}")
        )
    else:
        comps.append(
            Component("redundancy", "A second copy elsewhere", 0, 10, False, "No stored copy")
        )

    # 3. Recovery key custody.
    if e.key_verified:
        comps.append(
            Component(
                "key",
                "Recovery key proven",
                20,
                20,
                True,
                "You proved you hold a key that opens a real backup",
            )
        )
    elif e.key_exported:
        comps.append(
            Component(
                "key",
                "Recovery key proven",
                8,
                20,
                False,
                "Exported, but never verified: paste it into 'Verify custody'",
            )
        )
    else:
        comps.append(
            Component(
                "key", "Recovery key proven", 0, 20, False, "The recovery key was never exported"
            )
        )

    # 4. A restore path.
    parts = int(e.server_online) + int(e.healthy_destinations > 0)
    pts = {2: 15, 1: 7, 0: 0}[parts]
    why = []
    if not e.server_online:
        why.append("the server's agent is offline")
    if e.healthy_destinations == 0:
        why.append("no destination holding a copy tested healthy")
    comps.append(
        Component(
            "path",
            "A working restore path",
            pts,
            15,
            parts == 2,
            "Agent online and storage reachable" if parts == 2 else "; ".join(why).capitalize(),
        )
    )

    # 5. A recent successful recovery test.
    fresh_s = e.fresh_days * 86_400
    if e.last_pass_at is None:
        detail = "Never test-restored" if e.last_test_at is None else "No passing recovery test"
        comps.append(Component("test", "Recent recovery test", 0, 20, False, detail))
    else:
        age = (e.now - e.last_pass_at).total_seconds()
        frac = _linear(age, fresh_s / 2, fresh_s)
        pts = round(8 + 12 * frac) if age <= fresh_s else 0
        comps.append(
            Component(
                "test",
                "Recent recovery test",
                pts,
                20,
                age <= fresh_s,
                f"Last passed {_ago(age)} ago" + ("" if age <= fresh_s else " (too old to count)"),
            )
        )
    if e.last_test_passed is False:
        comps[-1] = Component(
            "test", "Recent recovery test", 0, 20, False, "The latest recovery test FAILED"
        )

    score = sum(c.points for c in comps)
    test_ok = comps[-1].ok is True and e.last_test_passed is not False
    never_tested = e.last_pass_at is None

    if e.last_backup_at is None:
        return Readiness(0, "unprotected", "No backup has succeeded yet", comps, None, None, True)
    if e.corrupt_copies and e.live_copies == 0:
        score = min(score, 25)
        return Readiness(
            score,
            "at_risk",
            "Every stored copy failed verification",
            comps,
            e.last_backup_at,
            e.last_pass_at,
            never_tested,
        )
    if e.last_test_passed is False:
        score = min(score, 49)
        return Readiness(
            score,
            "at_risk",
            "The latest recovery test failed: this backup may not restore",
            comps,
            e.last_backup_at,
            e.last_pass_at,
            never_tested,
        )
    if not test_ok:
        score = min(score, UNPROVEN_CAP)
        return Readiness(
            score,
            "unproven",
            "Backed up, but never proven to restore",
            comps,
            e.last_backup_at,
            e.last_pass_at,
            never_tested,
        )
    if score >= 85 and e.key_verified and comps[0].ok:
        return Readiness(
            score,
            "recoverable",
            "Proven recoverable",
            comps,
            e.last_backup_at,
            e.last_pass_at,
            False,
        )
    if score < 50:
        return Readiness(
            score,
            "at_risk",
            "Several protections are missing",
            comps,
            e.last_backup_at,
            e.last_pass_at,
            False,
        )
    missing = [c.label.lower() for c in comps if c.ok is False]
    return Readiness(
        score,
        "partial",
        "Restores in test; still missing: " + ", ".join(missing),
        comps,
        e.last_backup_at,
        e.last_pass_at,
        False,
    )


def _ago(seconds: float) -> str:
    s = int(max(seconds, 0))
    if s < 3600:
        return f"{max(s // 60, 1)} min"
    if s < 86_400:
        return f"{s // 3600} h"
    return f"{s // 86_400} d"


def expected_interval_s(job: BackupJob, now: datetime) -> int:
    if job.schedule_kind == "interval" and job.schedule_every_s:
        return int(job.schedule_every_s)
    if job.schedule_kind == "cron" and job.schedule_cron:
        try:
            it = croniter(job.schedule_cron, now)
            a, b = it.get_next(datetime), it.get_next(datetime)
            return max(int((b - a).total_seconds()), 60)
        except (ValueError, KeyError):
            pass
    return DEFAULT_INTERVAL_S


async def compute(
    session: AsyncSession, org_id: uuid.UUID, jobs: list[BackupJob], fresh_days: int
) -> dict[uuid.UUID, Readiness]:
    """Readiness of each job, gathered with one query per kind of evidence."""
    if not jobs:
        return {}
    now = datetime.now(UTC)
    ids = [j.id for j in jobs]
    runs: dict[uuid.UUID, BackupRun] = {}
    for run in await session.scalars(
        select(BackupRun)
        .where(
            BackupRun.org_id == org_id,
            BackupRun.job_id.in_(ids),
            BackupRun.status.in_(("succeeded", "partial")),
        )
        .order_by(BackupRun.job_id, BackupRun.finished_at.desc())
        .distinct(BackupRun.job_id)
    ):
        runs[run.job_id] = run
    artifacts: dict[uuid.UUID, list[BackupArtifact]] = {}
    run_ids = [r.id for r in runs.values()]
    if run_ids:
        for a in await session.scalars(
            select(BackupArtifact).where(BackupArtifact.run_id.in_(run_ids))
        ):
            artifacts.setdefault(a.run_id, []).append(a)
    keys = {
        k.id: k
        for k in await session.scalars(select(EncryptionKey).where(EncryptionKey.org_id == org_id))
    }
    servers = {
        s.id: s for s in await session.scalars(select(Server).where(Server.org_id == org_id))
    }
    dests: dict[uuid.UUID, Destination] = {
        d.id: d
        for d in await session.scalars(select(Destination).where(Destination.org_id == org_id))
    }
    from backupvault.jobs.models import JobDestination

    configured: dict[uuid.UUID, int] = {}
    for jd in await session.scalars(
        select(JobDestination).where(
            JobDestination.org_id == org_id, JobDestination.job_id.in_(ids)
        )
    ):
        configured[jd.job_id] = configured.get(jd.job_id, 0) + 1
    tests: dict[uuid.UUID, list[RecoveryTest]] = {}
    for t in await session.scalars(
        select(RecoveryTest)
        .where(
            RecoveryTest.org_id == org_id,
            RecoveryTest.job_id.in_(ids),
            RecoveryTest.status.in_(("passed", "failed", "error")),
        )
        .order_by(RecoveryTest.finished_at.desc())
    ):
        tests.setdefault(t.job_id, []).append(t)

    out: dict[uuid.UUID, Readiness] = {}
    for job in jobs:
        last_run = runs.get(job.id)
        arts = artifacts.get(last_run.id, []) if last_run else []
        live = [a for a in arts if a.status in LIVE_ARTIFACT_STATUSES]
        key = keys.get(job.key_id)
        server = servers.get(job.server_id)
        jt = tests.get(job.id, [])
        passed = [t for t in jt if t.status == "passed"]
        e = Evidence(
            now=now,
            interval_s=expected_interval_s(job, now),
            fresh_days=job.recovery_test_every_days * 2
            if job.recovery_test_every_days
            else fresh_days,
            last_backup_at=last_run.finished_at if last_run else None,
            last_backup_verified=any(a.status == "verified" for a in live),
            corrupt_copies=sum(1 for a in arts if a.status == "corrupt"),
            live_copies=len(live),
            configured_destinations=max(configured.get(job.id, 1), 1),
            key_exported=bool(key and key.recovery_exported_at),
            key_verified=bool(key and key.recovery_verified_at),
            server_online=bool(server and server.status == "ready"),
            healthy_destinations=sum(
                1 for a in live if (d := dests.get(a.destination_id)) and d.status == "ok"
            ),
            last_test_at=jt[0].finished_at if jt else None,
            last_test_passed=(jt[0].status == "passed") if jt else None,
            last_pass_at=passed[0].finished_at if passed else None,
        )
        out[job.id] = evaluate(e)
    return out


def as_dict(r: Readiness) -> dict[str, Any]:
    return {
        "score": r.score,
        "level": r.level,
        "headline": r.headline,
        "never_tested": r.never_tested,
        "last_backup_at": r.last_backup_at,
        "last_pass_at": r.last_pass_at,
        "components": [c.__dict__ for c in r.components],
    }


__all__ = ["Evidence", "Readiness", "as_dict", "compute", "evaluate"]

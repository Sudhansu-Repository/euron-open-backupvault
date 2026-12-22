"""Retention: which backups a policy lets go of.

``evaluate`` is a pure function. Whatever a policy says, it never lets go of

* a protected backup,
* the newest verified backup of the job (so deleting can never leave a job with nothing
  proven restorable), nor
* a backup that a kept incremental backup builds on (its chain).

``apply`` runs it for one job and marks the losing artifacts for deletion; the worker's
deletion sweep removes them through an agent.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


@dataclass(frozen=True)
class Candidate:
    run_id: uuid.UUID
    finished_at: datetime
    protected: bool = False
    verified: bool = False
    base_run_id: uuid.UUID | None = None


@dataclass(frozen=True)
class Rule:
    keep_last: int = 0
    keep_daily: int = 0
    keep_weekly: int = 0
    keep_monthly: int = 0
    max_age_days: int | None = None


@dataclass
class Decision:
    keep: dict[uuid.UUID, str] = field(default_factory=dict)
    delete: set[uuid.UUID] = field(default_factory=set)


def _first_per_bucket(ordered: list[Candidate], count: int, bucket: object) -> set[uuid.UUID]:
    """The newest run of each of the most recent ``count`` distinct buckets."""
    seen: list[object] = []
    kept: set[uuid.UUID] = set()
    for c in ordered:
        b = bucket(c)  # type: ignore[operator]
        if b in seen:
            continue
        if len(seen) >= count:
            break
        seen.append(b)
        kept.add(c.run_id)
    return kept


def evaluate(candidates: list[Candidate], rule: Rule | None, now: datetime) -> Decision:
    ordered = sorted(candidates, key=lambda c: (c.finished_at, str(c.run_id)), reverse=True)
    by_id = {c.run_id: c for c in ordered}
    decision = Decision()
    if not ordered:
        return decision
    if rule is None:
        decision.keep = {c.run_id: "no retention policy" for c in ordered}
        return decision

    keep: dict[uuid.UUID, str] = {}
    for c in ordered[: rule.keep_last]:
        keep[c.run_id] = f"one of the last {rule.keep_last}"
    for run_id in _first_per_bucket(ordered, rule.keep_daily, lambda c: c.finished_at.date()):
        keep.setdefault(run_id, f"newest of its day (last {rule.keep_daily} days)")
    for run_id in _first_per_bucket(
        ordered, rule.keep_weekly, lambda c: c.finished_at.isocalendar()[:2]
    ):
        keep.setdefault(run_id, f"newest of its week (last {rule.keep_weekly} weeks)")
    for run_id in _first_per_bucket(
        ordered, rule.keep_monthly, lambda c: (c.finished_at.year, c.finished_at.month)
    ):
        keep.setdefault(run_id, f"newest of its month (last {rule.keep_monthly} months)")
    if rule.max_age_days is not None:
        cutoff = now - timedelta(days=rule.max_age_days)
        for run_id in [r for r in keep if by_id[r].finished_at < cutoff]:
            del keep[run_id]

    # The guarantees. They override the policy and the age cap.
    for c in ordered:
        if c.protected:
            keep[c.run_id] = "protected"
    newest_verified = next((c for c in ordered if c.verified), None)
    if newest_verified is not None:
        keep.setdefault(newest_verified.run_id, "the newest verified backup")
    if not keep:
        keep[ordered[0].run_id] = "the newest backup (a job is never left empty)"

    # Chains: a kept incremental needs every backup it builds on.
    for run_id in list(keep):
        base = by_id[run_id].base_run_id
        while base is not None and base in by_id:
            keep.setdefault(base, "the base of a kept incremental backup")
            base = by_id[base].base_run_id

    decision.keep = keep
    decision.delete = {c.run_id for c in ordered if c.run_id not in keep}
    return decision


async def apply(
    session: AsyncSession, job_id: uuid.UUID, now: datetime, grace_s: int
) -> list[uuid.UUID]:
    """Mark the artifacts of every run the job's policy lets go of. Returns those run ids."""
    from backupvault.jobs.models import BackupJob
    from backupvault.policies.models import RetentionPolicy
    from backupvault.runs.models import LIVE_ARTIFACT_STATUSES, BackupArtifact, BackupRun

    job = await session.get(BackupJob, job_id)
    if job is None or job.policy_id is None:
        return []
    policy = await session.get(RetentionPolicy, job.policy_id)
    if policy is None:
        return []
    runs = list(
        await session.scalars(
            select(BackupRun).where(
                BackupRun.job_id == job_id,
                BackupRun.status.in_(("succeeded", "partial")),
                BackupRun.finished_at.is_not(None),
            )
        )
    )
    arts = list(
        await session.scalars(
            select(BackupArtifact).where(
                BackupArtifact.job_id == job_id, BackupArtifact.status.in_(LIVE_ARTIFACT_STATUSES)
            )
        )
    )
    verified = {a.run_id for a in arts if a.status == "verified"}
    live_runs = {a.run_id for a in arts}
    candidates = [
        Candidate(r.id, r.finished_at, r.protected, r.id in verified, r.base_run_id)  # type: ignore[arg-type]
        for r in runs
        if r.id in live_runs
    ]
    decision = evaluate(
        candidates,
        Rule(
            policy.keep_last,
            policy.keep_daily,
            policy.keep_weekly,
            policy.keep_monthly,
            policy.max_age_days,
        ),
        now,
    )
    doomed = decision.delete
    for a in arts:
        if a.run_id in doomed:
            a.status, a.delete_after = "deleting", now + timedelta(seconds=grace_s)
    return sorted(doomed, key=str)

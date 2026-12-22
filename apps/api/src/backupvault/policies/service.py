from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from backupvault.audit.service import record
from backupvault.core.errors import ConflictError
from backupvault.core.scope import ScopedRepository
from backupvault.jobs.models import BackupJob
from backupvault.orgs.access import Member
from backupvault.policies.models import RetentionPolicy
from backupvault.policies.schemas import PolicyCreate, PolicyOut, PolicyUpdate


class PolicyRepository(ScopedRepository[RetentionPolicy]):
    model = RetentionPolicy
    noun = "Retention policy"


async def _out(session: AsyncSession, m: Member, rows: list[RetentionPolicy]) -> list[PolicyOut]:
    counts = {
        k: int(v)
        for k, v in (
            await session.execute(
                select(BackupJob.policy_id, func.count())
                .where(BackupJob.org_id == m.org_id, BackupJob.policy_id.is_not(None))
                .group_by(BackupJob.policy_id)
            )
        ).tuples()
    }
    return [
        PolicyOut(
            id=p.id,
            org_id=p.org_id,
            name=p.name,
            keep_last=p.keep_last,
            keep_daily=p.keep_daily,
            keep_weekly=p.keep_weekly,
            keep_monthly=p.keep_monthly,
            max_age_days=p.max_age_days,
            jobs=counts.get(p.id, 0),
            created_at=p.created_at,
        )
        for p in rows
    ]


async def list_out(session: AsyncSession, m: Member) -> list[PolicyOut]:
    rows = await PolicyRepository(session, m.scope).all(order_by=[RetentionPolicy.name])
    return await _out(session, m, rows)


async def get_out(session: AsyncSession, m: Member, pid: uuid.UUID) -> PolicyOut:
    return (await _out(session, m, [await PolicyRepository(session, m.scope).require(pid)]))[0]


async def create(session: AsyncSession, m: Member, body: PolicyCreate) -> RetentionPolicy:
    m.require("admin", "Creating a retention policy")
    repo = PolicyRepository(session, m.scope)
    if await repo.all(RetentionPolicy.name == body.name):
        raise ConflictError("A policy with this name already exists", code="name_taken")
    p = repo.add(RetentionPolicy(**body.model_dump(exclude={"org_id"})))
    await session.flush()
    record(
        session,
        m.actor,
        "policy.created",
        target_type="policy",
        target_id=p.id,
        org_id=m.org_id,
        name=p.name,
    )
    await session.commit()
    return p


async def update(session: AsyncSession, m: Member, pid: uuid.UUID, body: PolicyUpdate) -> None:
    m.require("admin", "Editing a retention policy")
    p = await PolicyRepository(session, m.scope).require(pid)
    changes = body.model_dump(exclude_unset=True)
    for k, v in changes.items():
        setattr(p, k, v)
    record(
        session,
        m.actor,
        "policy.updated",
        target_type="policy",
        target_id=p.id,
        org_id=m.org_id,
        **changes,
    )
    await session.commit()


async def delete(session: AsyncSession, m: Member, pid: uuid.UUID) -> None:
    m.require("admin", "Deleting a retention policy")
    repo = PolicyRepository(session, m.scope)
    p = await repo.require(pid)
    if (await _out(session, m, [p]))[0].jobs:
        raise ConflictError("Backup jobs still use this policy", code="in_use")
    record(
        session,
        m.actor,
        "policy.deleted",
        target_type="policy",
        target_id=p.id,
        org_id=m.org_id,
        name=p.name,
    )
    await repo.delete(p)
    await session.commit()

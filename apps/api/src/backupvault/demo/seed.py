"""``backupvault seed``: Northwind Labs, protected for real.

Everything here goes through the same service layer the API uses, against the real agent,
real databases and real destinations of the Compose stack: the server is enrolled, the
destinations are tested, backups are taken and verified, a recovery key is exported and its
custody proven, recovery tests restore into throwaway containers, and one backup is restored
into a second database instance. One job is left deliberately never test-restored, and one
fails, so the dashboard shows the difference between "backed up" and "provably recoverable".
Idempotent: a second run only prints the logins.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backupvault.audit.service import Actor
from backupvault.core.config import Settings, get_settings
from backupvault.core.container import Container
from backupvault.core.db import import_all_models
from backupvault.core.security import hash_password
from backupvault.destinations import service as destinations
from backupvault.destinations.schemas import DestinationCreate
from backupvault.jobs import service as jobs
from backupvault.jobs.models import BackupJob
from backupvault.jobs.schemas import JobCreate, RecoveryCheck, Schedule
from backupvault.keys import service as keys
from backupvault.keys.schemas import KeyCreate
from backupvault.notifications import service as notifications
from backupvault.notifications.schemas import ChannelCreate
from backupvault.orgs import service as orgs
from backupvault.orgs.access import Member
from backupvault.orgs.models import Membership, Organization, User
from backupvault.policies import service as policies
from backupvault.policies.schemas import PolicyCreate
from backupvault.recovery import service as recovery
from backupvault.resources import service as resources
from backupvault.resources.schemas import ConnectionCreate, SourceCreate
from backupvault.restores import service as restores
from backupvault.restores.schemas import RestoreExecuteIn, RestorePlanIn, RestoreTarget
from backupvault.runs import service as runs
from backupvault.runs.models import BackupArtifact, BackupRun
from backupvault.servers import service as servers
from backupvault.servers.models import Server
from backupvault.servers.schemas import ServerCreate

ORG_NAME = "Northwind Labs"
PEOPLE = [
    ("priya.raman@northwind.example", "Priya Raman", "admin"),
    ("daniel.okafor@northwind.example", "Daniel Okafor", "operator"),
    ("lena.fischer@northwind.example", "Lena Fischer", "viewer"),
]


def say(message: str) -> None:
    print(f"  {message}", flush=True)


async def _has_active_test(session: AsyncSession, job_id: uuid.UUID) -> bool:
    """True when a recovery test for the job is queued or running.

    The worker queues a scheduled test as soon as a job with a test cadence has a stored
    backup, so the seed must reuse it: asking for a second one is refused (one test per job).
    """
    from backupvault.recovery.models import RecoveryTest

    found = await session.scalar(
        select(RecoveryTest.id)
        .where(RecoveryTest.job_id == job_id, RecoveryTest.status.in_(("queued", "running")))
        .limit(1)
    )
    return found is not None


async def _until(check: Any, what: str, timeout_s: float = 600, every_s: float = 2) -> Any:
    deadline = asyncio.get_running_loop().time() + timeout_s
    while True:
        value = await check()
        if value:
            return value
        if asyncio.get_running_loop().time() > deadline:
            raise RuntimeError(f"timed out waiting for {what}")
        await asyncio.sleep(every_s)


async def _member(session: AsyncSession, org_id: Any, email: str) -> Member:
    user = await orgs.user_by_email(session, email)
    assert user is not None
    membership = await session.get(Membership, (org_id, user.id))
    assert membership is not None
    return Member(user, org_id, membership.role, Actor(user.id, user.email, membership.role))


async def _people(session: AsyncSession, settings: Settings) -> Organization:
    existing = await session.scalar(select(Organization).where(Organization.name == ORG_NAME))
    if existing is not None:
        return existing
    users: dict[str, User] = {}
    for email, name, _ in PEOPLE:
        user = await orgs.user_by_email(session, email)
        if user is None:
            user = User(
                email=email,
                name=name,
                role="user",
                password_hash=hash_password(settings.demo_password),
            )
            session.add(user)
            await session.flush()
        users[email] = user
    admin = users[PEOPLE[0][0]]
    org = await orgs.create_for(session, admin, ORG_NAME, Actor(admin.id, admin.email, "user"))
    for email, _, role in PEOPLE[1:]:
        session.add(Membership(org_id=org.id, user_id=users[email].id, role=role))
    await session.commit()
    return org


def _logins(settings: Settings) -> None:
    print("\n  Demo logins (password for all three): " + settings.demo_password)
    for email, name, role in PEOPLE:
        print(f"    {role:<9} {name:<15} {email}")


async def run() -> None:
    settings = get_settings()
    import_all_models()
    container = Container.build(settings)
    try:
        await _seed(container, settings)
    finally:
        await container.close()


async def _seed(container: Container, settings: Settings) -> None:
    db = container.db.sessionmaker
    async with db() as session:
        already = await session.scalar(select(Organization.id).where(Organization.name == ORG_NAME))
        org = await _people(session, settings)
    if already is not None:
        say("Northwind Labs is already seeded.")
        _logins(settings)
        return

    print("\nSeeding Northwind Labs with real backups. This takes a few minutes.\n")
    async with db() as session:
        admin = await _member(session, org.id, PEOPLE[0][0])
        operator = await _member(session, org.id, PEOPLE[1][0])

        say("registering the server and enrolling its agent")
        server, install = await servers.create(
            container, session, admin, ServerCreate(org_id=org.id, name=settings.demo_server_name)
        )
        token = re.search(r"token=([^\"&]+)", install.command)
        assert token is not None
        config = {
            "gateway_url": settings.agent_gateway_url, "enrollment_token": token.group(1),
            "server_id": str(server.id), "data_dir": "/var/lib/backupvault",
            "recovery_network": settings.recovery_network,
        }  # fmt: skip
        target = Path("/enroll") / f"{settings.demo_server_name}.json"
        tmp = target.with_suffix(".tmp")
        tmp.write_text(json.dumps(config))
        tmp.chmod(0o600)
        os.replace(tmp, target)
        server_id = server.id

    async def online() -> bool:
        async with db() as s:
            row = await s.get(Server, server_id)
            return bool(row and row.status == "ready")

    await _until(online, "the demo server's agent to enroll", 240)
    say("the agent is online")

    async with db() as session:
        admin = await _member(session, org.id, PEOPLE[0][0])
        operator = await _member(session, org.id, PEOPLE[1][0])
        key = await keys.create(
            container, session, admin, KeyCreate(org_id=org.id, name="Production")
        )
        policy = await policies.create(
            session,
            admin,
            PolicyCreate(
                org_id=org.id,
                name="Standard",
                keep_last=7,
                keep_daily=7,
                keep_weekly=4,
                keep_monthly=6,
            ),
        )

        dest_specs = [
            DestinationCreate(org_id=org.id, name="Local vault", kind="local", config={"path": "/vault"}),
            DestinationCreate(
                org_id=org.id, name="Object storage", kind="s3",
                config={"bucket": "northwind-backups", "endpoint": settings.aws_endpoint_url or "http://floci:4566", "region": "us-east-1", "prefix": "backupvault", "create_bucket": True},
                secrets={"access_key_id": "test", "secret_access_key": "test"},
            ),
            DestinationCreate(
                org_id=org.id, name="Offsite SFTP", kind="sftp",
                config={"host": "sftp", "port": 22, "username": "backup", "path": "/home/backup/backups"},
                secrets={"password": settings.demo_sftp_password},
            ),
        ]  # fmt: skip
        dests = []
        for spec in dest_specs:
            d = await destinations.create(container, session, admin, spec)
            checked = await destinations.check(container, session, admin, d.id, server_id)
            say(f"destination {d.name}: {checked.status}")
            dests.append(d)

        async def conn(name: str, **kw: Any) -> Any:
            c = await resources.create_connection(
                container,
                session,
                operator,
                ConnectionCreate(org_id=org.id, server_id=server_id, name=name, **kw),
            )
            out = await resources.check_connection(container, session, operator, c.id)
            say(f"database {name}: {out.status}")
            return c

        orders = await conn(
            "Orders PostgreSQL",
            engine="postgresql",
            host="pg-source",
            port=5432,
            database="northwind",
            username="northwind",
            password="northwind-demo",
        )
        billing = await conn(
            "Billing MySQL",
            engine="mysql",
            host="mysql-source",
            port=3306,
            database="billing",
            username="billing",
            password="billing-demo",
        )
        cms = await conn("CMS SQLite", engine="sqlite", path="/srv/data/cms.db")
        staging = await conn(
            "Staging PostgreSQL",
            engine="postgresql",
            host="pg-source",
            port=5432,
            database="northwind",
            username="northwind",
            password="wrong-password",
        )
        await conn(
            "Restore target PostgreSQL",
            engine="postgresql",
            host="pg-target",
            port=5432,
            database="northwind_restored",
            username="restore",
            password="restore-demo",
        )
        await conn(
            "Restore target MySQL",
            engine="mysql",
            host="mysql-target",
            port=3306,
            database="billing_restored",
            username="root",
            password="restore-demo",
        )
        web = await resources.create_source(
            session,
            operator,
            SourceCreate(
                org_id=org.id,
                server_id=server_id,
                name="Web app",
                paths=["/srv/app"],
                exclude=["logs", "cache", "*.log"],
            ),
        )

        await notifications.create(
            container,
            session,
            admin,
            ChannelCreate(
                org_id=org.id, name="Ops email", kind="email", target="ops@northwind.example"
            ),
        )

        def job(name: str, **kw: Any) -> JobCreate:
            return JobCreate(org_id=org.id, name=name, key_id=key.id, policy_id=policy.id, **kw)

        everywhere = [d.id for d in dests]
        job_orders = await jobs.create(container, session, operator, job(
            "Orders database nightly", connection_id=orders.id, destination_ids=everywhere,
            schedule=Schedule(kind="cron", cron="0 2 * * *"), recovery_test_every_days=7,
            recovery_checks=[RecoveryCheck(name="all orders restored", sql="SELECT count(*) FROM orders", expect="1800")],
        ))  # fmt: skip
        job_billing = await jobs.create(container, session, operator, job(
            "Billing database daily", connection_id=billing.id, destination_ids=[dests[0].id, dests[1].id],
            schedule=Schedule(kind="interval", every_s=86_400),
        ))  # fmt: skip
        job_cms = await jobs.create(container, session, operator, job(
            "CMS database hourly", connection_id=cms.id, destination_ids=[dests[0].id],
            schedule=Schedule(kind="interval", every_s=3600), recovery_test_every_days=7,
        ))  # fmt: skip
        job_files = await jobs.create(container, session, operator, job(
            "Web app files daily", source_id=web.id, destination_ids=[dests[1].id, dests[2].id],
            schedule=Schedule(kind="interval", every_s=86_400), mode="incremental", recovery_test_every_days=7,
        ))  # fmt: skip
        job_staging = await jobs.create(container, session, operator, job(
            "Staging database nightly", connection_id=staging.id, destination_ids=[dests[0].id],
            schedule=Schedule(kind="cron", cron="30 2 * * *"), retry_max=0,
        ))  # fmt: skip
        key_id, org_id = key.id, org.id
        ids = {
            "orders": job_orders.id,
            "billing": job_billing.id,
            "cms": job_cms.id,
            "files": job_files.id,
            "staging": job_staging.id,
        }

    async def run_job(name: str, times: int = 1) -> None:
        for _ in range(times):
            async with db() as s:
                j = await s.get(BackupJob, ids[name])
                assert j is not None
                run = await runs.request_run(
                    container, s, j, trigger="manual", actor=Actor(None, "seed", "system")
                )
                await s.commit()
                assert run is not None
                run_id = run.id

            async def finished(rid: Any = run_id) -> bool:
                async with db() as s2:
                    r = await s2.get(BackupRun, rid)
                    return bool(r and r.status in ("succeeded", "partial", "failed", "cancelled"))

            await _until(finished, f"the {name} backup", 900)
            async with db() as s3:
                r = await s3.get(BackupRun, run_id)
                say(f"backup {name}: {r.status if r else '?'}")

    for name, times in (("orders", 1), ("billing", 1), ("cms", 1), ("files", 2), ("staging", 1)):
        await run_job(name, times)

    async def verified() -> bool:
        async with db() as s:
            rows = list(
                await s.scalars(
                    select(BackupArtifact).where(
                        BackupArtifact.org_id == org_id,
                        BackupArtifact.status.in_(("available", "verified")),
                    )
                )
            )
            return bool(rows) and all(a.status == "verified" for a in rows)

    say("waiting for every stored copy to be verified")
    await _until(verified, "verification", 900)

    async with db() as session:
        admin = await _member(session, org_id, PEOPLE[0][0])
        operator = await _member(session, org_id, PEOPLE[1][0])
        exported = await keys.export_recovery(container, session, admin, key_id)
        proof = await keys.verify_custody(container, session, admin, key_id, exported.recovery_key)
        say(f"recovery key exported and proven: {proof.detail}")
        for name in ("orders", "cms", "files"):
            j = await session.get(BackupJob, ids[name])
            assert j is not None
            if await _has_active_test(session, j.id):
                say(
                    f"recovery test for {name}: already under way (queued by the schedule), reusing it"
                )
                continue
            await recovery.create_manual(container, session, operator, j.id, None)

    async def tested() -> bool:
        async with db() as s:
            from backupvault.recovery.models import RecoveryTest

            rows = list(await s.scalars(select(RecoveryTest).where(RecoveryTest.org_id == org_id)))
            return bool(rows) and all(t.status in ("passed", "failed", "error") for t in rows)

    say("running recovery tests (real restores into throwaway targets)")
    await _until(tested, "recovery tests", 900)

    async with db() as session:
        operator = await _member(session, org_id, PEOPLE[1][0])
        from backupvault.resources.models import DbConnection

        target = await session.scalar(
            select(DbConnection).where(
                DbConnection.org_id == org_id, DbConnection.name == "Restore target PostgreSQL"
            )
        )
        assert target is not None
        plan = await restores.plan(container, session, operator, RestorePlanIn(
            org_id=org_id, job_id=ids["orders"], at=datetime.now(UTC) + timedelta(minutes=1),
            target=RestoreTarget(connection_id=target.id),
        ))  # fmt: skip
        await restores.execute_request(
            container, session, operator, plan.id, RestoreExecuteIn(plan_hash=plan.plan_hash)
        )
        restore_id = plan.id

    async def restored() -> bool:
        async with db() as s:
            from backupvault.restores.models import RestoreJob

            r = await s.get(RestoreJob, restore_id)
            return bool(r and r.status in ("succeeded", "failed"))

    await _until(restored, "the restore", 600)
    say("orders database restored into a second PostgreSQL instance")
    print("\nDone.")
    _logins(settings)

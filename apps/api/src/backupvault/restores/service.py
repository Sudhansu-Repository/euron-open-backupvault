"""Restores: plan, preview, confirm, execute.

Planning never changes anything. It picks the backup (a run, or the newest at or before a
time), picks a stored copy, asks the target's agent whether the target already holds data,
and returns what would happen with a hash. Executing needs that hash back; an overwrite
needs the typed phrase on top. The agent refuses a non-empty target on its own account too,
so the rule holds even if this check were bypassed.
"""

from __future__ import annotations

import hashlib
import json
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
from backupvault.orgs.access import Member
from backupvault.resources import service as resources
from backupvault.resources.models import DbConnection
from backupvault.restores.models import RestoreJob
from backupvault.restores.schemas import RestoreExecuteIn, RestoreOut, RestorePlanIn
from backupvault.runs import refs
from backupvault.runs.models import BackupRun, RunManifest
from backupvault.servers.models import Server

FAMILY = {"postgresql": "postgresql", "mysql": "mysql", "mariadb": "mysql", "sqlite": "sqlite"}
DEFAULT_BYTES_PER_S = 40_000_000


class RestoreRepository(ScopedRepository[RestoreJob]):
    model = RestoreJob
    noun = "Restore"


def to_out(r: RestoreJob, job_name: str) -> RestoreOut:
    return RestoreOut(
        id=r.id,
        org_id=r.org_id,
        job_id=r.job_id,
        job_name=job_name,
        run_id=r.run_id,
        status=r.status,
        request=r.request,
        plan=r.plan,
        plan_hash=r.plan_hash,
        overwrite=r.overwrite,
        result=r.result,
        error=r.error,
        created_at=r.created_at,
        started_at=r.started_at,
        finished_at=r.finished_at,
    )


async def _estimate_seconds(
    session: AsyncSession, job_id: uuid.UUID, source_bytes: int | None
) -> int:
    """From this job's past restores when there are any, otherwise a conservative guess."""
    rows = await session.scalars(
        select(RestoreJob)
        .where(RestoreJob.job_id == job_id, RestoreJob.status == "succeeded")
        .order_by(RestoreJob.finished_at.desc())
        .limit(5)
    )
    rates = []
    for r in rows:
        ms, n = (r.result or {}).get("duration_ms"), (r.plan or {}).get("source_bytes")
        if ms and n:
            rates.append(n / max(ms / 1000, 0.5))
    rate = sum(rates) / len(rates) if rates else DEFAULT_BYTES_PER_S
    return max(int((source_bytes or 0) / rate) + 5, 5)


async def _choose_run(
    session: AsyncSession, m: Member, body: RestorePlanIn
) -> tuple[BackupRun, BackupJob]:
    if body.run_id:
        run = await session.scalar(
            select(BackupRun).where(BackupRun.org_id == m.org_id, BackupRun.id == body.run_id)
        )
    else:
        run = await session.scalar(
            select(BackupRun)
            .where(
                BackupRun.org_id == m.org_id,
                BackupRun.job_id == body.job_id,
                BackupRun.status.in_(("succeeded", "partial")),
                BackupRun.finished_at <= body.at,
            )
            .order_by(BackupRun.finished_at.desc())
            .limit(1)
        )
    if run is None:
        raise UnprocessableError(
            "No backup matches: there is none at or before that time", code="no_backup"
        )
    job = await session.get(BackupJob, run.job_id)
    if job is None:
        raise UnprocessableError("The job of this backup was deleted", code="job_gone")
    if run.status not in ("succeeded", "partial"):
        raise UnprocessableError("That run did not produce a backup", code="not_a_backup")
    return run, job


async def plan(
    container: Container, session: AsyncSession, m: Member, body: RestorePlanIn
) -> RestoreOut:
    m.require("operator", "Planning a restore")
    run, job = await _choose_run(session, m, body)
    copy = await refs.pick_copy(session, run.id)
    request: dict[str, Any] = {
        "tables": body.tables,
        "paths": body.paths,
        "target": {k: str(v) for k, v in body.target.model_dump(exclude_none=True).items()},
        "requested_time": body.at.isoformat() if body.at else None,
    }
    warnings: list[str] = []
    preview_params: dict[str, Any]
    if job.kind == "database":
        if not body.target.connection_id:
            raise UnprocessableError(
                "Choose the database connection to restore into", code="target_required"
            )
        conn = await session.scalar(
            select(DbConnection).where(
                DbConnection.org_id == m.org_id, DbConnection.id == body.target.connection_id
            )
        )
        src = await session.get(DbConnection, job.connection_id)
        if conn is None or src is None:
            raise UnprocessableError("That connection was not found", code="not_found")
        if FAMILY[conn.engine] != FAMILY[src.engine]:
            raise UnprocessableError(
                f"A {src.engine} backup cannot be restored into {conn.engine}",
                code="engine_mismatch",
            )
        if body.tables and src.engine != "postgresql":
            raise UnprocessableError(
                "Restoring selected tables is supported for PostgreSQL backups only",
                code="tables_unsupported",
            )
        target_server, target_label = conn.server_id, f"{conn.name} ({conn.database or conn.path})"
        if conn.id == src.id:
            warnings.append("This restores into the very database the backup came from.")
        target_conn = await resources.agent_connection(container, conn)
        preview_op, preview_params = "restore.database", {"connection": target_conn}
    else:
        if not (body.target.server_id and body.target.path):
            raise UnprocessableError(
                "Choose a server and a directory to restore into", code="target_required"
            )
        srv = await session.scalar(
            select(Server).where(Server.org_id == m.org_id, Server.id == body.target.server_id)
        )
        if srv is None:
            raise UnprocessableError("That server was not found", code="not_found")
        target_server, target_label = srv.id, f"{body.target.path} on {srv.name}"
        preview_op, preview_params = "restore.files", {}
    if job.kind != "database":
        warnings.append(
            f"Files keep their full source path under {body.target.path}: a file backed up "
            f"from /srv/app/config.yml is restored to {str(body.target.path).rstrip('/')}"
            "/srv/app/config.yml."
        )
    target_srv = await session.get(Server, target_server)
    assert target_srv is not None
    if target_srv.status != "ready":
        raise UnprocessableError(
            f"The target server '{target_srv.name}' is offline", code="target_offline"
        )
    await session.commit()
    if job.kind == "database":
        res = await agents.run(
            container,
            m.scope,
            target_server,
            preview_op,
            {"preview": True, "target": target_label},
            secrets={"artifact": {}, "target": preview_params["connection"], "preview": True},
            timeout_s=60,
        )
    else:
        res = await agents.run(
            container,
            m.scope,
            target_server,
            preview_op,
            {"preview": True, "target": target_label},
            secrets={"target": body.target.path, "chain": [], "preview": True},
            timeout_s=60,
        )
    if not res.ok:
        raise UnprocessableError(
            f"Could not inspect the restore target: {res.error}", code="preview_failed"
        )
    target_empty = bool((res.result or {}).get("target_empty", True))
    if not target_empty:
        warnings.append("The target already contains data. Restoring will overwrite it.")
    chain = [r.id for r in await refs.chain_for(session, run)] if job.kind == "files" else [run.id]
    plan_doc: dict[str, Any] = {
        "run_id": str(run.id),
        "run_finished_at": run.finished_at.isoformat() if run.finished_at else None,
        "job": job.name,
        "kind": job.kind,
        "copy_destination": str(copy.destination_id),
        "chain": [str(c) for c in chain],
        "target": target_label,
        "target_server_id": str(target_server),
        "target_empty": target_empty,
        "target_tables": (res.result or {}).get("target_tables", {}),
        "tables": body.tables,
        "paths": body.paths,
        "source_bytes": run.source_bytes,
        "estimated_seconds": await _estimate_seconds(session, job.id, run.source_bytes),
        "destructive": not target_empty,
        "warnings": warnings,
        "confirm_phrase": f"restore {job.name}",
        "note": (
            "This restores one backup: the one you picked, or the newest that finished at or "
            "before the time you chose. Nothing is replayed on top of it, so changes made "
            "after that backup are not included."
        ),
    }
    digest = hashlib.sha256(
        json.dumps({**plan_doc, "request": request}, sort_keys=True, default=str).encode()
    ).hexdigest()
    row = RestoreJob(
        id=uuid.uuid4(),
        job_id=job.id,
        run_id=run.id,
        status="planned",
        target_server_id=target_server,
        request=request,
        plan=plan_doc,
        plan_hash=digest,
        requested_by=m.user_id,
        created_at=datetime.now(UTC),
    )
    RestoreRepository(session, m.scope).add(row)
    record(
        session,
        m.actor,
        "restore.planned",
        target_type="restore",
        target_id=row.id,
        org_id=m.org_id,
        job_id=job.id,
        run=run.id,
        target=target_label,
    )
    await session.commit()
    return to_out(row, job.name)


async def execute_request(
    container: Container, session: AsyncSession, m: Member, rid: uuid.UUID, body: RestoreExecuteIn
) -> RestoreOut:
    m.require("operator", "Restoring")
    row = await RestoreRepository(session, m.scope).require(rid, lock=True)
    job = await session.get(BackupJob, row.job_id)
    if row.status != "planned":
        raise ConflictError("This restore was already started", code="already_started")
    if body.plan_hash != row.plan_hash:
        raise UnprocessableError(
            "The plan changed or the hash is wrong: review the plan again", code="plan_mismatch"
        )
    destructive = not row.plan.get("target_empty", True)
    if destructive:
        if not body.overwrite:
            raise ConflictError(
                "The target is not empty. Restoring would overwrite its data; "
                "confirm the overwrite to continue",
                code="target_not_empty",
            )
        if body.confirm_text.strip() != row.plan["confirm_phrase"]:
            raise UnprocessableError(
                f"Type exactly '{row.plan['confirm_phrase']}' to confirm the overwrite",
                code="confirmation_required",
            )
    row.overwrite = bool(destructive and body.overwrite)
    row.status = "queued"
    record(
        session,
        m.actor,
        "restore.confirmed",
        target_type="restore",
        target_id=row.id,
        org_id=m.org_id,
        job_id=row.job_id,
        overwrite=row.overwrite,
        target=row.plan.get("target"),
    )
    await session.commit()
    await queue.wake(container.redis, queue.WORKER)
    return to_out(row, job.name if job else "?")


async def get_out(session: AsyncSession, m: Member, rid: uuid.UUID) -> RestoreOut:
    row = await RestoreRepository(session, m.scope).require(rid)
    job = await session.get(BackupJob, row.job_id)
    return to_out(row, job.name if job else "(deleted)")


async def list_out(session: AsyncSession, m: Member, limit: int = 50) -> list[RestoreOut]:
    rows = list(
        await session.scalars(
            select(RestoreJob)
            .where(RestoreJob.org_id == m.org_id)
            .order_by(RestoreJob.created_at.desc())
            .limit(limit)
        )
    )
    jobs = {
        j.id: j.name
        for j in await session.scalars(select(BackupJob).where(BackupJob.org_id == m.org_id))
    }
    return [to_out(r, jobs.get(r.job_id, "(deleted)")) for r in rows]


async def claim_next(container: Container) -> uuid.UUID | None:
    async with container.db.sessionmaker() as session:
        row = await session.scalar(
            select(RestoreJob)
            .where(RestoreJob.status == "queued")
            .order_by(RestoreJob.created_at)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        if row is None:
            return None
        row.status, row.started_at = "running", datetime.now(UTC)
        await session.commit()
        return row.id


async def fail_lost(container: Container) -> int:
    """A restore 'running' far longer than any restore may take lost its worker. Fail it, so
    the list does not show it as running forever; the person plans and runs it again."""
    now = datetime.now(UTC)
    cutoff = now - timedelta(seconds=container.settings.run_timeout_s + 300)
    async with container.db.sessionmaker() as session:
        result = await session.execute(
            update(RestoreJob)
            .where(RestoreJob.status == "running", RestoreJob.started_at < cutoff)
            .values(status="failed", finished_at=now, error="The worker running this was lost")
        )
        await session.commit()
        return int(result.rowcount or 0)  # type: ignore[attr-defined]


async def execute(container: Container, rid: uuid.UUID) -> None:
    async with container.db.sessionmaker() as session:
        row = await session.get(RestoreJob, rid)
        assert row is not None
        run = await session.get(BackupRun, row.run_id)
        job = await session.get(BackupJob, row.job_id)
        scope = OrgScope(row.org_id)
        try:
            if run is None or job is None:
                raise UnprocessableError("The backup or its job no longer exists", code="gone")
            target_server = row.target_server_id
            if job.kind == "database":
                copy = await refs.pick_copy(session, run.id)
                ref = await refs.artifact_ref(container, session, copy)
                cid = uuid.UUID(row.request["target"]["connection_id"])
                conn = await session.get(DbConnection, cid)
                assert conn is not None
                secrets = {
                    "artifact": ref,
                    "target": await resources.agent_connection(container, conn),
                    "overwrite": row.overwrite,
                    "tables": row.request.get("tables") or [],
                }
                op = "restore.database"
            else:
                chain = await refs.chain_for(session, run)
                links = []
                for r in chain:
                    art = await refs.pick_copy(session, r.id)
                    manifest = await session.get(RunManifest, r.id)
                    links.append(
                        {
                            "artifact": await refs.artifact_ref(container, session, art),
                            "deleted": (manifest.deleted if manifest else []),
                        }
                    )
                secrets = {
                    "chain": links,
                    "target": row.request["target"]["path"],
                    "paths": [p.strip("/") for p in row.request.get("paths") or []],
                    "overwrite": row.overwrite,
                }
                op = "restore.files"
            summary = {
                "restore": str(row.id),
                "run": str(run.id),
                "overwrite": row.overwrite,
                "target": row.plan.get("target"),
            }
            await session.commit()
        except Exception as exc:
            await _finish(container, rid, False, {}, str(exc))
            return
    try:
        res = await agents.run(
            container,
            scope,
            target_server,
            op,
            summary,
            secrets=secrets,
            timeout_s=container.settings.run_timeout_s,
        )
    except Exception as exc:
        await _finish(container, rid, False, {}, f"Could not start the restore: {exc}")
        raise
    await _finish(container, rid, res.ok, res.result or {}, res.error)


async def _finish(
    container: Container, rid: uuid.UUID, ok: bool, result: dict[str, Any], error: str | None
) -> None:
    async with container.db.sessionmaker() as session:
        row = await session.get(RestoreJob, rid)
        assert row is not None
        row.status = "succeeded" if ok else "failed"
        row.result, row.error, row.finished_at = (
            result,
            None if ok else (error or "The restore failed")[:2000],
            datetime.now(UTC),
        )
        record(
            session,
            SYSTEM,
            f"restore.{row.status}",
            target_type="restore",
            target_id=row.id,
            org_id=row.org_id,
            job_id=row.job_id,
            error=row.error,
        )
        await session.commit()
    metrics.RESTORES.labels("succeeded" if ok else "failed").inc()

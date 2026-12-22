"""Backup runs: queueing, claiming, executing and finishing them.

A run is claimed by a worker (``FOR UPDATE SKIP LOCKED``), which has an agent do the work:
dump or tar, compress, encrypt on the server, and write the artifact to every destination.
The control plane never touches the data. A failed attempt is retried with backoff on the
*same run row* and the same object keys, so a retry overwrites its own artifacts atomically
instead of leaving duplicates or partial files.
"""

from __future__ import annotations

import base64
import logging
import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from backupvault.agents import service as agents
from backupvault.audit.service import SYSTEM, Actor, record
from backupvault.core import metrics, queue
from backupvault.core.container import Container
from backupvault.core.errors import ConflictError
from backupvault.core.scope import OrgScope
from backupvault.destinations import service as dest_service
from backupvault.destinations.models import Destination
from backupvault.jobs.models import BackupJob, JobDestination
from backupvault.keys import service as keys_service
from backupvault.keys.models import EncryptionKey
from backupvault.logs.redaction import Redactor
from backupvault.notifications import service as notify
from backupvault.resources import service as resources
from backupvault.resources.models import DbConnection, FileSource
from backupvault.runs import retention
from backupvault.runs.models import (
    LIVE_ARTIFACT_STATUSES,
    BackupArtifact,
    BackupRun,
    RunManifest,
)
from backupvault.servers.models import Server

log = logging.getLogger("backupvault.runs")
MAX_FILE_ENTRIES = 250_000


class RunFailedError(Exception):
    """The attempt failed; ``detail`` carries what the agent still reported."""

    def __init__(self, message: str, detail: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.detail = detail or {}


class RunLog:
    """Timestamped lines of one run, with every secret value redacted."""

    def __init__(self, redactor: Redactor) -> None:
        self._lines: list[str] = []
        self._redact = redactor
        self._t0 = time.monotonic()

    def add(self, message: str) -> None:
        self._lines.append(f"[{time.monotonic() - self._t0:7.1f}s] {self._redact(message)}")

    def text(self) -> str:
        return "\n".join(self._lines) + "\n"


async def request_run(
    container: Container,
    session: AsyncSession,
    job: BackupJob,
    *,
    trigger: str,
    actor: Actor,
    idempotency_key: str | None = None,
) -> BackupRun | None:
    """Queue a run. A manual request while one is active is refused; a scheduled request with
    an idempotency key that already exists (two workers scheduling the same slot) is a no-op."""
    active = await session.scalar(
        select(BackupRun.id)
        .where(BackupRun.job_id == job.id, BackupRun.status.in_(("queued", "running")))
        .limit(1)
    )
    if active is not None:
        if trigger == "manual":
            raise ConflictError("This job already has a run in progress", code="run_active")
        return None
    run = BackupRun(
        id=uuid.uuid4(),
        org_id=job.org_id,
        job_id=job.id,
        trigger=trigger,
        status="queued",
        priority=job.priority,
        idempotency_key=idempotency_key,
        key_id=job.key_id,
        requested_by=actor.id,
        created_at=datetime.now(UTC),
    )
    try:
        async with session.begin_nested():
            session.add(run)
            await session.flush()
    except IntegrityError:
        return None
    record(
        session,
        actor,
        "run.queued",
        target_type="run",
        target_id=run.id,
        org_id=job.org_id,
        job_id=job.id,
        trigger=trigger,
    )
    await queue.wake(container.redis, queue.WORKER)
    return run


async def claim_next(container: Container, worker: str) -> uuid.UUID | None:
    now = datetime.now(UTC)
    async with container.db.sessionmaker() as session:
        run = await session.scalar(
            select(BackupRun)
            .where(
                BackupRun.status == "queued",
                or_(BackupRun.not_before.is_(None), BackupRun.not_before <= now),
            )
            .order_by(BackupRun.priority.desc(), BackupRun.created_at)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        if run is None:
            return None
        run.status, run.claimed_by = "running", worker
        run.started_at = run.started_at or now
        await session.commit()
        return run.id


async def requeue_lost(container: Container) -> int:
    """A run that has been 'running' far longer than any run may take lost its worker."""
    cutoff = datetime.now(UTC) - timedelta(seconds=container.settings.run_timeout_s + 300)
    async with container.db.sessionmaker() as session:
        result = await session.execute(
            update(BackupRun)
            .where(BackupRun.status == "running", BackupRun.started_at < cutoff)
            .values(status="queued", claimed_by=None, error="The worker running this was lost")
        )
        await session.commit()
        return int(result.rowcount or 0)  # type: ignore[attr-defined]


def _object_key(run: BackupRun) -> str:
    return f"{run.job_id}/{run.created_at:%Y/%m}/{run.id}.bva"


async def _incremental_base(
    session: AsyncSession, job: BackupJob
) -> tuple[BackupRun | None, list[dict[str, Any]]]:
    """For an incremental files job: the newest restorable backup to build on, unless the
    chain already holds ``full_every`` backups (then a new full backup starts a new chain)."""
    if job.kind != "files" or job.mode != "incremental":
        return None, []
    base = await session.scalar(
        select(BackupRun)
        .join(BackupArtifact, BackupArtifact.run_id == BackupRun.id)
        .where(
            BackupRun.job_id == job.id,
            BackupRun.status.in_(("succeeded", "partial")),
            BackupArtifact.status.in_(LIVE_ARTIFACT_STATUSES),
        )
        .order_by(BackupRun.finished_at.desc())
        .limit(1)
    )
    if base is None:
        return None, []
    length, cur = 1, base
    while cur.base_run_id is not None and length < job.full_every + 1:
        parent = await session.get(BackupRun, cur.base_run_id)
        if parent is None:
            return None, []
        length, cur = length + 1, parent
    if length >= job.full_every:
        return None, []
    manifest = await session.get(RunManifest, base.id)
    return (base, manifest.entries) if manifest else (None, [])


async def execute(container: Container, run_id: uuid.UUID) -> None:
    try:
        await _attempt(container, run_id)
    except RunFailedError as exc:
        await _fail_or_retry(container, run_id, str(exc), exc.detail)
    except Exception as exc:
        log.exception("run %s crashed", run_id)
        await _fail_or_retry(container, run_id, f"{type(exc).__name__}: {exc}", {})


async def _attempt(container: Container, run_id: uuid.UUID) -> None:
    s = container.settings
    async with container.db.sessionmaker() as session:
        run = await session.get(BackupRun, run_id)
        assert run is not None
        job = await session.get(BackupJob, run.job_id)
        if job is None:
            raise RunFailedError("The job was deleted")
        scope = OrgScope(run.org_id)
        server = await session.get(Server, job.server_id)
        key = await session.get(EncryptionKey, job.key_id if run.key_id is None else run.key_id)
        if server is None or key is None:
            raise RunFailedError("The server or the encryption key no longer exists")
        if server.status != "ready":
            raise RunFailedError(
                f"The server '{server.name}' is offline: its agent is not connected"
            )
        link_rows = await session.scalars(
            select(JobDestination)
            .where(JobDestination.job_id == job.id)
            .order_by(JobDestination.position)
        )
        dests = [d for jd in link_rows if (d := await session.get(Destination, jd.destination_id))]
        if not dests:
            raise RunFailedError("The job has no destination")

        # One data key per run, kept across retries so every copy opens with the same
        # wrapped key; the artifact header carries a fresh random nonce prefix per attempt.
        if run.wrapped_dek is None:
            dek, run.wrapped_dek = await keys_service.new_data_key(container, key)
            run.key_id = key.id
        else:
            dek = await keys_service.unwrap_for_run(container, key, run.wrapped_dek)

        secrets_for_log: dict[str, str] = {}
        full: dict[str, Any] = {
            "run_id": str(run.id),
            "name": job.name,
            "compression_level": job.compression_level,
            "bandwidth_kbps": job.bandwidth_kbps,
            "sealing": {
                "key_id": str(key.id),
                "dek": base64.b64encode(dek).decode(),
                "wrapped_dek": base64.b64encode(run.wrapped_dek).decode(),
            },
            "destinations": [],
            "meta": {"job": job.name, "job_id": str(job.id), "kind": job.kind},
        }
        for d in dests:
            spec = await dest_service.agent_spec(container, d)
            secrets_for_log.update({f"dest:{d.name}:{k}": v for k, v in spec["secrets"].items()})
            full["destinations"].append({"dest": spec, "key": _object_key(run)})
        base_run: BackupRun | None = None
        if job.kind == "database":
            conn = await session.get(DbConnection, job.connection_id)
            assert conn is not None
            full["connection"] = await resources.agent_connection(container, conn)
            if full["connection"]["password"]:
                secrets_for_log["db:password"] = full["connection"]["password"]
            op, target = "backup.database", conn.name
        else:
            src = await session.get(FileSource, job.source_id)
            assert src is not None
            full["source"] = {
                "paths": src.paths,
                "include": src.include,
                "exclude": src.exclude,
                "follow_symlinks": src.follow_symlinks,
            }
            base_run, prev_entries = await _incremental_base(session, job)
            if base_run is not None:
                full["prev_index"] = {"entries": prev_entries}
                full["base_artifact_id"] = str(base_run.id)
            op, target = "backup.files", src.name
        run.base_run_id = base_run.id if base_run else None
        rlog = RunLog(Redactor(secrets_for_log))
        rlog.add(f"attempt {run.attempt}: {job.kind} backup of {target} on {server.name}")
        rlog.add(
            f"{len(dests)} destination(s): "
            + ", ".join(d.name for d in dests)
            + (f"; incremental on run {base_run.id}" if base_run else "")
        )
        await session.commit()
        job_server, job_name, job_kind, org_id = job.server_id, job.name, job.kind, run.org_id
        dest_names = {str(d.id): d for d in dests}
        run_id_s, attempt = str(run.id), run.attempt

    summary = {
        "run_id": run_id_s,
        "name": job_name,
        "attempt": attempt,
        "destinations": list(dest_names),
    }
    result = await agents.run(
        container, scope, job_server, op, summary, secrets=full, timeout_s=s.run_timeout_s
    )
    res = result.result or {}
    rlog.add(
        f"the agent finished in {res.get('duration_ms', '?')} ms"
        if result.ok
        else f"the agent failed: {result.error}"
    )
    copies = res.get("artifacts") or []
    ok_copies = [c for c in copies if c.get("ok")]
    for c in copies:
        d = dest_names.get(c.get("destination_id", ""))
        rlog.add(
            f"  {d.name if d else c.get('destination_id')}: "
            + (f"stored {c.get('size')} bytes" if c.get("ok") else f"FAILED {c.get('error')}")
        )
    if not ok_copies:
        raise RunFailedError(result.error or "No destination received the backup", res)

    entries = (res.get("index") or {}).get("entries") or []
    if len(entries) > MAX_FILE_ENTRIES:
        raise RunFailedError(
            f"This source has {len(entries)} files; 0.1.0 indexes up to "
            f"{MAX_FILE_ENTRIES} per source. "
            "Split it into several sources."
        )
    now = datetime.now(UTC)
    async with container.db.sessionmaker() as session:
        run = await session.get(BackupRun, run_id)
        job = await session.get(BackupJob, run.job_id) if run else None
        assert run is not None
        kind = "tar" if job_kind == "files" else _db_kind(res, full)
        existing = {
            a.destination_id: a
            for a in await session.scalars(
                select(BackupArtifact).where(BackupArtifact.run_id == run.id)
            )
        }
        for c in copies:
            did = uuid.UUID(c["destination_id"])
            art = existing.get(did) or BackupArtifact(
                id=uuid.uuid4(),
                org_id=run.org_id,
                run_id=run.id,
                job_id=run.job_id,
                destination_id=did,
                object_key=c.get("key") or _object_key(run),
                kind=kind,
                created_at=now,
            )
            if c.get("ok"):
                art.status, art.error = "available", None
                art.size_bytes, art.sha256 = c.get("size"), res.get("sha256")
                art.verified_at, art.verify_error = None, None
                art.verify_requested_at = now if job and job.verify_after else None
            else:
                art.status, art.error = "failed", str(c.get("error"))[:1000]
            art.object_key = c.get("key") or art.object_key
            session.add(art)
        run.finished_at = now
        run.status = "succeeded" if len(ok_copies) == len(copies) else "partial"
        run.error = (
            None
            if run.status == "succeeded"
            else f"{len(copies) - len(ok_copies)} destination(s) failed; they will be repaired"
        )
        run.source_bytes, run.stored_bytes = res.get("source_bytes"), res.get("stored_bytes")
        run.stats = {
            "chunks": res.get("chunks"),
            "duration_ms": res.get("duration_ms"),
            **(res.get("stats") or {}),
        }
        run.fingerprint = res.get("fingerprint")
        if job_kind == "files":
            idx = res.get("index") or {}
            manifest = await session.get(RunManifest, run.id) or RunManifest(
                run_id=run.id, org_id=run.org_id
            )
            manifest.entries, manifest.deleted = entries, idx.get("deleted") or []
            manifest.entry_count = len(entries)
            session.add(manifest)
        rlog.add(f"run {run.status}")
        await _store_log(container, run, rlog)
        if job:
            job.last_run_at = now
        if run.status == "partial":
            notify.emit(
                session,
                run.org_id,
                "backup.partial",
                f"Backup '{job_name}' stored only some copies",
                {
                    "job": job_name,
                    "run": str(run.id),
                    "failed_destinations": len(copies) - len(ok_copies),
                },
            )
        record(
            session,
            SYSTEM,
            f"run.{run.status}",
            target_type="run",
            target_id=run.id,
            org_id=run.org_id,
            job_id=run.job_id,
            stored_bytes=run.stored_bytes,
        )
        await session.commit()
        started, stored = run.started_at, run.stored_bytes or 0
    metrics.RUNS.labels(job_kind, run.status).inc()
    log.info("run finished", extra={"outcome": run.status, "run": str(run_id)})
    metrics.RUN_BYTES.labels(job_kind).inc(stored)
    if started:
        metrics.RUN_SECONDS.labels(job_kind).observe((now - started).total_seconds())
    try:
        async with container.db.sessionmaker() as session:
            await retention.apply(session, run.job_id, datetime.now(UTC), s.delete_grace_s)
            await session.commit()
    except Exception:
        log.exception("retention failed for job %s", run.job_id)
    del org_id


def _db_kind(res: dict[str, Any], full: dict[str, Any]) -> str:
    return {
        "postgresql": "pg_custom",
        "mysql": "mysql_sql",
        "mariadb": "mysql_sql",
        "sqlite": "sqlite",
    }.get(full["connection"]["engine"], "sql")


async def _store_log(container: Container, run: BackupRun, rlog: RunLog) -> None:
    text = rlog.text()
    run.log_excerpt = text[-container.settings.run_log_max_chars :]
    key = f"runs/{run.org_id}/{run.id}.log"
    try:
        await container.storage.put(key, text.encode(), "text/plain")
        run.log_key = key
    except Exception:
        log.warning("could not archive the log of run %s", run.id, exc_info=True)


async def _fail_or_retry(
    container: Container, run_id: uuid.UUID, message: str, detail: dict[str, Any]
) -> None:
    s = container.settings
    now = datetime.now(UTC)
    async with container.db.sessionmaker() as session:
        run = await session.get(BackupRun, run_id)
        if run is None:
            return
        job = await session.get(BackupJob, run.job_id)
        retry_max = job.retry_max if job else 0
        run.error = message[:4000]
        line = f"attempt {run.attempt} failed: {message}"
        run.log_excerpt = (run.log_excerpt + "\n" + line)[-s.run_log_max_chars :]
        if run.attempt <= retry_max:
            run.status, run.claimed_by = "queued", None
            run.not_before = now + timedelta(seconds=s.run_retry_backoff_s * run.attempt)
            run.attempt += 1
            record(
                session,
                SYSTEM,
                "run.retry_scheduled",
                target_type="run",
                target_id=run.id,
                org_id=run.org_id,
                job_id=run.job_id,
                attempt=run.attempt,
                error=message[:300],
            )
        else:
            run.status, run.finished_at = "failed", now
            if job:
                job.last_run_at = now
            notify.emit(
                session,
                run.org_id,
                "backup.failed",
                f"Backup '{job.name if job else run.job_id}' failed",
                {
                    "job": job.name if job else str(run.job_id),
                    "run": str(run.id),
                    "error": message[:500],
                    "attempts": run.attempt,
                },
            )
            record(
                session,
                SYSTEM,
                "run.failed",
                target_type="run",
                target_id=run.id,
                org_id=run.org_id,
                job_id=run.job_id,
                error=message[:300],
            )
            metrics.RUNS.labels(job.kind if job else "unknown", "failed").inc()
            log.info("run finished", extra={"outcome": "failed", "run": str(run.id)})
        await session.commit()
    await queue.wake(container.redis, queue.WORKER)

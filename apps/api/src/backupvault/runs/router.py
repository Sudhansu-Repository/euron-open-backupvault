from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime

from fastapi import APIRouter, Query, Response
from fastapi.responses import StreamingResponse
from sqlalchemy import select

from backupvault.audit.service import record
from backupvault.core.deps import ContainerDep
from backupvault.core.errors import ConflictError, NotFoundError
from backupvault.core.schemas import Page
from backupvault.destinations import reader
from backupvault.destinations import service as dest_service
from backupvault.destinations.models import Destination
from backupvault.jobs.models import BackupJob
from backupvault.orgs.access import CallerDep
from backupvault.runs import queries, service
from backupvault.runs.models import LIVE_ARTIFACT_STATUSES, BackupArtifact, BackupRun, RunManifest
from backupvault.runs.schemas import EntriesOut, EntryOut, ProtectIn, RunDetail, RunOut

router = APIRouter(prefix="/api/v1", tags=["backup runs"])


@router.post(
    "/jobs/{jid}/run", response_model=RunOut, status_code=202, summary="Back up now (operators)"
)
async def run_now(jid: uuid.UUID, caller: CallerDep, container: ContainerDep) -> RunOut:
    m = await caller.for_row(BackupJob, jid, "operator")
    job = await caller.session.get(BackupJob, jid)
    assert job is not None
    run = await service.request_run(container, caller.session, job, trigger="manual", actor=m.actor)
    await caller.session.commit()
    assert run is not None
    page = await queries.get_detail(caller.session, m, run.id)
    return RunOut(**page.model_dump(exclude={"log", "fingerprint"}))


@router.get("/runs", response_model=Page[RunOut], summary="Backup history, newest first")
async def list_runs(
    org_id: uuid.UUID,
    caller: CallerDep,
    job_id: uuid.UUID | None = None,
    status: str | None = None,
    cursor: str | None = None,
    limit: int = Query(25, ge=1, le=100),
) -> Page[RunOut]:
    m = await caller.in_org(org_id)
    return await queries.list_page(
        caller.session, m, job_id=job_id, status=status, cursor=cursor, limit=limit
    )


@router.get("/runs/{rid}", response_model=RunDetail, summary="One run with its copies and log")
async def get_run(rid: uuid.UUID, caller: CallerDep) -> RunDetail:
    m = await caller.for_row(BackupRun, rid)
    return await queries.get_detail(caller.session, m, rid)


@router.get("/runs/{rid}/log", summary="The full run log", response_class=Response)
async def run_log(rid: uuid.UUID, caller: CallerDep, container: ContainerDep) -> Response:
    m = await caller.for_row(BackupRun, rid)
    run = await caller.session.scalar(
        select(BackupRun).where(BackupRun.org_id == m.org_id, BackupRun.id == rid)
    )
    assert run is not None
    text = run.log_excerpt
    if run.log_key:
        try:
            text = (await container.storage.get(run.log_key)).decode(errors="replace")
        except Exception:
            text = run.log_excerpt
    return Response(text, media_type="text/plain; charset=utf-8")


@router.get(
    "/runs/{rid}/entries", response_model=EntriesOut, summary="Browse the files of a backup"
)
async def entries(
    rid: uuid.UUID, caller: CallerDep, q: str = "", limit: int = Query(200, ge=1, le=1000)
) -> EntriesOut:
    m = await caller.for_row(BackupRun, rid)
    manifest = await caller.session.scalar(
        select(RunManifest).where(RunManifest.org_id == m.org_id, RunManifest.run_id == rid)
    )
    if manifest is None:
        raise NotFoundError("This backup has no file index (it is a database backup)")
    needle = q.strip().lower()
    hits = [e for e in manifest.entries if not needle or needle in str(e.get("path", "")).lower()]
    return EntriesOut(
        total=len(hits),
        entries=[
            EntryOut(
                path=e["path"],
                type=e["type"],
                size=int(e.get("size", 0)),
                mode=int(e.get("mode", 0)),
                mtime=int(e.get("mtime", 0)),
                in_archive=bool(e.get("in_archive")),
            )
            for e in hits[:limit]
        ],
        truncated=len(hits) > limit,
    )


@router.post("/runs/{rid}/cancel", response_model=RunOut, summary="Cancel a queued run (operators)")
async def cancel_run(rid: uuid.UUID, caller: CallerDep) -> RunOut:
    m = await caller.for_row(BackupRun, rid, "operator")
    run = await caller.session.scalar(
        select(BackupRun).where(BackupRun.id == rid).with_for_update()
    )
    assert run is not None
    if run.status != "queued":
        raise ConflictError("Only a queued run can be cancelled", code="not_queued")
    run.status, run.finished_at = "cancelled", datetime.now(UTC)
    record(
        caller.session,
        m.actor,
        "run.cancelled",
        target_type="run",
        target_id=run.id,
        org_id=m.org_id,
        job_id=run.job_id,
    )
    await caller.session.commit()
    d = await queries.get_detail(caller.session, m, rid)
    return RunOut(**d.model_dump(exclude={"log", "fingerprint"}))


@router.post(
    "/runs/{rid}/protect",
    response_model=RunOut,
    summary="Protect a backup from retention (operators)",
)
async def protect_run(rid: uuid.UUID, body: ProtectIn, caller: CallerDep) -> RunOut:
    m = await caller.for_row(BackupRun, rid, "operator")
    run = await caller.session.scalar(
        select(BackupRun).where(BackupRun.id == rid).with_for_update()
    )
    assert run is not None
    run.protected = body.protected
    record(
        caller.session,
        m.actor,
        "run.protected" if body.protected else "run.unprotected",
        target_type="run",
        target_id=run.id,
        org_id=m.org_id,
        job_id=run.job_id,
    )
    await caller.session.commit()
    d = await queries.get_detail(caller.session, m, rid)
    return RunOut(**d.model_dump(exclude={"log", "fingerprint"}))


@router.post(
    "/runs/{rid}/verify",
    response_model=RunOut,
    status_code=202,
    summary="Re-read every copy and check it (operators)",
)
async def verify_run(rid: uuid.UUID, caller: CallerDep, container: ContainerDep) -> RunOut:
    from backupvault.core import queue

    m = await caller.for_row(BackupRun, rid, "operator")
    now = datetime.now(UTC)
    arts = list(
        await caller.session.scalars(
            select(BackupArtifact).where(
                BackupArtifact.run_id == rid, BackupArtifact.status.in_(LIVE_ARTIFACT_STATUSES)
            )
        )
    )
    for a in arts:
        a.verify_requested_at = now
    record(
        caller.session,
        m.actor,
        "run.verify_requested",
        target_type="run",
        target_id=rid,
        org_id=m.org_id,
        copies=len(arts),
    )
    await caller.session.commit()
    await queue.wake(container.redis, queue.WORKER)
    d = await queries.get_detail(caller.session, m, rid)
    return RunOut(**d.model_dump(exclude={"log", "fingerprint"}))


@router.delete("/runs/{rid}", status_code=202, summary="Delete a backup and its copies (operators)")
async def delete_run(rid: uuid.UUID, caller: CallerDep) -> Response:
    m = await caller.for_row(BackupRun, rid, "operator")
    run = await caller.session.scalar(
        select(BackupRun).where(BackupRun.id == rid).with_for_update()
    )
    assert run is not None
    if run.protected:
        raise ConflictError(
            "This backup is protected: remove the protection first", code="protected"
        )
    if run.status in ("queued", "running"):
        raise ConflictError("This run is still in progress", code="run_active")
    arts = list(
        await caller.session.scalars(
            select(BackupArtifact).where(
                BackupArtifact.run_id == rid,
                BackupArtifact.status.in_(
                    (*LIVE_ARTIFACT_STATUSES, "failed", "missing", "corrupt")
                ),
            )
        )
    )
    # Never leave a job without a verified backup, and never orphan an incremental's base.
    others = await caller.session.scalar(
        select(BackupArtifact.id)
        .where(
            BackupArtifact.job_id == run.job_id,
            BackupArtifact.run_id != rid,
            BackupArtifact.status == "verified",
        )
        .limit(1)
    )
    if any(a.status == "verified" for a in arts) and others is None:
        raise ConflictError(
            "This is the only verified backup of the job: it cannot be deleted",
            code="last_verified",
        )
    child = await caller.session.scalar(
        select(BackupRun.id)
        .where(BackupRun.base_run_id == rid, BackupRun.status.in_(("succeeded", "partial")))
        .limit(1)
    )
    if child is not None:
        raise ConflictError(
            "A later incremental backup builds on this one: delete that first",
            code="has_dependents",
        )
    now = datetime.now(UTC)
    for a in arts:
        a.status, a.delete_after = "deleting", now
    record(
        caller.session,
        m.actor,
        "run.deleted",
        target_type="run",
        target_id=rid,
        org_id=m.org_id,
        job_id=run.job_id,
        copies=len(arts),
    )
    await caller.session.commit()
    return Response(status_code=202)


@router.get("/artifacts/{aid}/download", summary="Download one encrypted copy (operators)")
async def download(aid: uuid.UUID, caller: CallerDep, container: ContainerDep) -> StreamingResponse:
    m = await caller.for_row(BackupArtifact, aid, "operator")
    art = await caller.session.scalar(
        select(BackupArtifact).where(BackupArtifact.org_id == m.org_id, BackupArtifact.id == aid)
    )
    assert art is not None
    if art.status not in LIVE_ARTIFACT_STATUSES:
        raise ConflictError("This copy is not available", code="not_available")
    dest = await caller.session.get(Destination, art.destination_id)
    assert dest is not None
    reader.ensure_streamable(dest)
    secrets = await dest_service.open_secrets(container, dest)
    key, size = art.object_key, art.size_bytes
    record(
        caller.session,
        m.actor,
        "artifact.downloaded",
        target_type="artifact",
        target_id=aid,
        org_id=m.org_id,
        job_id=art.job_id,
    )
    await caller.session.commit()

    async def body() -> AsyncIterator[bytes]:
        async for chunk in reader.stream(dest, secrets, key):
            yield chunk

    headers = {
        "content-disposition": f'attachment; filename="{aid}.bva"',
        "cache-control": "no-store",
    }
    if size:
        headers["content-length"] = str(size)
    return StreamingResponse(body(), media_type="application/octet-stream", headers=headers)

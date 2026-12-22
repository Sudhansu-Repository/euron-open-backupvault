from __future__ import annotations

import uuid

from fastapi import APIRouter, Query, Response

from backupvault.core.deps import ContainerDep
from backupvault.jobs import service
from backupvault.jobs.models import BackupJob
from backupvault.jobs.schemas import JobCreate, JobOut, JobUpdate
from backupvault.orgs.access import CallerDep

router = APIRouter(prefix="/api/v1/jobs", tags=["backup jobs"])


@router.get("", response_model=list[JobOut], summary="Backup jobs with their readiness")
async def list_jobs(org_id: uuid.UUID, caller: CallerDep, container: ContainerDep) -> list[JobOut]:
    return await service.list_out(container, caller.session, await caller.in_org(org_id))


@router.post("", response_model=JobOut, status_code=201, summary="Create a backup job (operators)")
async def create_job(body: JobCreate, caller: CallerDep, container: ContainerDep) -> JobOut:
    m = await caller.in_org(body.org_id)
    job = await service.create(container, caller.session, m, body)
    return await service.get_out(container, caller.session, m, job.id)


@router.get("/{jid}", response_model=JobOut, summary="One job")
async def get_job(jid: uuid.UUID, caller: CallerDep, container: ContainerDep) -> JobOut:
    m = await caller.for_row(BackupJob, jid)
    return await service.get_out(container, caller.session, m, jid)


@router.patch("/{jid}", response_model=JobOut, summary="Edit a job (operators)")
async def update_job(
    jid: uuid.UUID, body: JobUpdate, caller: CallerDep, container: ContainerDep
) -> JobOut:
    m = await caller.for_row(BackupJob, jid)
    await service.update(caller.session, m, jid, body)
    return await service.get_out(container, caller.session, m, jid)


@router.delete(
    "/{jid}", status_code=204, summary="Delete a job, and optionally its stored backups (operators)"
)
async def delete_job(
    jid: uuid.UUID,
    caller: CallerDep,
    container: ContainerDep,
    delete_backups: bool = Query(
        False,
        description=(
            "Also remove every stored backup of the job from its destinations. Without it, a "
            "job that still has stored backups is refused (409 job_has_backups)."
        ),
    ),
) -> Response:
    m = await caller.for_row(BackupJob, jid)
    await service.delete_job(container, caller.session, m, jid, delete_backups=delete_backups)
    return Response(status_code=204)

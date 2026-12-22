from __future__ import annotations

import uuid

from fastapi import APIRouter

from backupvault.core.deps import ContainerDep
from backupvault.jobs.models import BackupJob
from backupvault.orgs.access import CallerDep
from backupvault.recovery import service
from backupvault.recovery.models import RecoveryTest
from backupvault.recovery.schemas import RecoveryTestOut

router = APIRouter(prefix="/api/v1", tags=["recovery tests"])


@router.get(
    "/recovery-tests", response_model=list[RecoveryTestOut], summary="Recovery tests, newest first"
)
async def list_tests(
    org_id: uuid.UUID, caller: CallerDep, job_id: uuid.UUID | None = None
) -> list[RecoveryTestOut]:
    return await service.list_out(caller.session, await caller.in_org(org_id), job_id)


@router.post(
    "/jobs/{jid}/recovery-test",
    response_model=RecoveryTestOut,
    status_code=202,
    summary="Restore the newest backup into a throwaway target and check it (operators)",
)
async def run_test(
    jid: uuid.UUID, caller: CallerDep, container: ContainerDep, run_id: uuid.UUID | None = None
) -> RecoveryTestOut:
    m = await caller.for_row(BackupJob, jid, "operator")
    t = await service.create_manual(container, caller.session, m, jid, run_id)
    job = await caller.session.get(BackupJob, jid)
    return service.to_out(t, job.name if job else "")


@router.get("/recovery-tests/{tid}", response_model=RecoveryTestOut, summary="One recovery test")
async def get_test(tid: uuid.UUID, caller: CallerDep) -> RecoveryTestOut:
    m = await caller.for_row(RecoveryTest, tid)
    t = await service.TestRepository(caller.session, m.scope).require(tid)
    job = await caller.session.get(BackupJob, t.job_id)
    return service.to_out(t, job.name if job else "(deleted)")

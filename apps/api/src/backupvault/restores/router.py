from __future__ import annotations

import uuid

from fastapi import APIRouter

from backupvault.core.deps import ContainerDep
from backupvault.orgs.access import CallerDep
from backupvault.restores import service
from backupvault.restores.models import RestoreJob
from backupvault.restores.schemas import RestoreExecuteIn, RestoreOut, RestorePlanIn

router = APIRouter(prefix="/api/v1/restores", tags=["restores"])


@router.get("", response_model=list[RestoreOut], summary="Restores, newest first")
async def list_restores(org_id: uuid.UUID, caller: CallerDep) -> list[RestoreOut]:
    return await service.list_out(caller.session, await caller.in_org(org_id))


@router.post(
    "/plan",
    response_model=RestoreOut,
    status_code=201,
    summary="Preview a restore: nothing changes until it is confirmed (operators)",
)
async def plan_restore(
    body: RestorePlanIn, caller: CallerDep, container: ContainerDep
) -> RestoreOut:
    return await service.plan(container, caller.session, await caller.in_org(body.org_id), body)


@router.get("/{rid}", response_model=RestoreOut, summary="One restore")
async def get_restore(rid: uuid.UUID, caller: CallerDep) -> RestoreOut:
    m = await caller.for_row(RestoreJob, rid)
    return await service.get_out(caller.session, m, rid)


@router.post(
    "/{rid}/execute",
    response_model=RestoreOut,
    status_code=202,
    summary="Confirm and run a planned restore; an overwrite needs the typed phrase (operators)",
)
async def execute_restore(
    rid: uuid.UUID, body: RestoreExecuteIn, caller: CallerDep, container: ContainerDep
) -> RestoreOut:
    m = await caller.for_row(RestoreJob, rid, "operator")
    return await service.execute_request(container, caller.session, m, rid, body)

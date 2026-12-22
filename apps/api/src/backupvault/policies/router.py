from __future__ import annotations

import uuid

from fastapi import APIRouter, Response

from backupvault.orgs.access import CallerDep
from backupvault.policies import service
from backupvault.policies.models import RetentionPolicy
from backupvault.policies.schemas import PolicyCreate, PolicyOut, PolicyUpdate

router = APIRouter(prefix="/api/v1/policies", tags=["retention policies"])


@router.get("", response_model=list[PolicyOut], summary="Retention policies")
async def list_policies(org_id: uuid.UUID, caller: CallerDep) -> list[PolicyOut]:
    return await service.list_out(caller.session, await caller.in_org(org_id))


@router.post("", response_model=PolicyOut, status_code=201, summary="Create a policy (admins)")
async def create_policy(body: PolicyCreate, caller: CallerDep) -> PolicyOut:
    m = await caller.in_org(body.org_id)
    p = await service.create(caller.session, m, body)
    return await service.get_out(caller.session, m, p.id)


@router.patch("/{pid}", response_model=PolicyOut, summary="Edit a policy (admins)")
async def update_policy(pid: uuid.UUID, body: PolicyUpdate, caller: CallerDep) -> PolicyOut:
    m = await caller.for_row(RetentionPolicy, pid)
    await service.update(caller.session, m, pid, body)
    return await service.get_out(caller.session, m, pid)


@router.delete("/{pid}", status_code=204, summary="Delete an unused policy (admins)")
async def delete_policy(pid: uuid.UUID, caller: CallerDep) -> Response:
    m = await caller.for_row(RetentionPolicy, pid)
    await service.delete(caller.session, m, pid)
    return Response(status_code=204)

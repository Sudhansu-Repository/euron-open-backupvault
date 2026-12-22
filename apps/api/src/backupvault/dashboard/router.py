from __future__ import annotations

import uuid

from fastapi import APIRouter

from backupvault.core.deps import ContainerDep
from backupvault.dashboard import service
from backupvault.dashboard.schemas import OverviewOut
from backupvault.orgs.access import CallerDep

router = APIRouter(tags=["dashboard"])


@router.get(
    "/api/v1/overview",
    response_model=OverviewOut,
    summary="Fleet counts, readiness per resource, a 14-day series and recent activity",
)
async def overview(org_id: uuid.UUID, caller: CallerDep, container: ContainerDep) -> OverviewOut:
    return await service.overview(container, caller.session, await caller.in_org(org_id))

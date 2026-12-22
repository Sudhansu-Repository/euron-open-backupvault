from __future__ import annotations

import uuid

from fastapi import APIRouter, Query, Response

from backupvault.core.deps import ContainerDep
from backupvault.destinations import service
from backupvault.destinations.models import Destination
from backupvault.destinations.schemas import DestinationCreate, DestinationOut, DestinationUpdate
from backupvault.orgs.access import CallerDep

router = APIRouter(prefix="/api/v1/destinations", tags=["destinations"])


@router.get("", response_model=list[DestinationOut], summary="Storage destinations (no secrets)")
async def list_destinations(org_id: uuid.UUID, caller: CallerDep) -> list[DestinationOut]:
    return await service.list_out(caller.session, await caller.in_org(org_id))


@router.post(
    "", response_model=DestinationOut, status_code=201, summary="Add a destination (admins)"
)
async def create_destination(
    body: DestinationCreate, caller: CallerDep, container: ContainerDep
) -> DestinationOut:
    m = await caller.in_org(body.org_id)
    d = await service.create(container, caller.session, m, body)
    return await service.get_out(caller.session, m, d.id)


@router.get("/{did}", response_model=DestinationOut, summary="One destination")
async def get_destination(did: uuid.UUID, caller: CallerDep) -> DestinationOut:
    m = await caller.for_row(Destination, did)
    return await service.get_out(caller.session, m, did)


@router.patch("/{did}", response_model=DestinationOut, summary="Edit a destination (admins)")
async def update_destination(
    did: uuid.UUID, body: DestinationUpdate, caller: CallerDep, container: ContainerDep
) -> DestinationOut:
    m = await caller.for_row(Destination, did)
    await service.update(container, caller.session, m, did, body)
    return await service.get_out(caller.session, m, did)


@router.post(
    "/{did}/check",
    response_model=DestinationOut,
    summary="Write, read back and delete a probe object through an agent (admins)",
)
async def check_destination(
    did: uuid.UUID,
    caller: CallerDep,
    container: ContainerDep,
    server_id: uuid.UUID | None = Query(
        None, description="Test from this server (default: any online one)"
    ),
) -> DestinationOut:
    m = await caller.for_row(Destination, did)
    return await service.check(container, caller.session, m, did, server_id)


@router.delete("/{did}", status_code=204, summary="Remove an unused destination (admins)")
async def delete_destination(did: uuid.UUID, caller: CallerDep) -> Response:
    m = await caller.for_row(Destination, did)
    await service.delete(caller.session, m, did)
    return Response(status_code=204)

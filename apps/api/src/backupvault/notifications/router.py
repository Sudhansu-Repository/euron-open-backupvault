from __future__ import annotations

import uuid

from fastapi import APIRouter, Response

from backupvault.core.deps import ContainerDep
from backupvault.notifications import service
from backupvault.notifications.models import EVENTS, NotificationChannel
from backupvault.notifications.schemas import ChannelCreate, ChannelOut, ChannelUpdate, EventOut
from backupvault.orgs.access import CallerDep

router = APIRouter(prefix="/api/v1/notifications", tags=["notifications"])


@router.get("/events", response_model=list[str], summary="The events a channel can subscribe to")
async def event_names() -> list[str]:
    return list(EVENTS)


@router.get("/channels", response_model=list[ChannelOut], summary="Notification channels")
async def list_channels(org_id: uuid.UUID, caller: CallerDep) -> list[ChannelOut]:
    return await service.list_out(caller.session, await caller.in_org(org_id))


@router.post(
    "/channels", response_model=ChannelOut, status_code=201, summary="Add a channel (admins)"
)
async def create_channel(
    body: ChannelCreate, caller: CallerDep, container: ContainerDep
) -> ChannelOut:
    c = await service.create(container, caller.session, await caller.in_org(body.org_id), body)
    return service.to_out(c)


@router.patch("/channels/{cid}", response_model=ChannelOut, summary="Edit a channel (admins)")
async def update_channel(cid: uuid.UUID, body: ChannelUpdate, caller: CallerDep) -> ChannelOut:
    m = await caller.for_row(NotificationChannel, cid)
    await service.update(caller.session, m, cid, body)
    return service.to_out(await service.ChannelRepository(caller.session, m.scope).require(cid))


@router.post("/channels/{cid}/test", response_model=ChannelOut, summary="Send a test (admins)")
async def test_channel(cid: uuid.UUID, caller: CallerDep, container: ContainerDep) -> ChannelOut:
    m = await caller.for_row(NotificationChannel, cid)
    return await service.send_test(container, caller.session, m, cid)


@router.delete("/channels/{cid}", status_code=204, summary="Remove a channel (admins)")
async def delete_channel(cid: uuid.UUID, caller: CallerDep) -> Response:
    m = await caller.for_row(NotificationChannel, cid)
    await service.delete(caller.session, m, cid)
    return Response(status_code=204)


@router.get("/history", response_model=list[EventOut], summary="Recent notifications")
async def history(org_id: uuid.UUID, caller: CallerDep) -> list[EventOut]:
    return await service.recent(caller.session, await caller.in_org(org_id))

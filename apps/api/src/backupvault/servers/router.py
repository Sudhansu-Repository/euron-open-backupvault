from __future__ import annotations

import uuid

from fastapi import APIRouter, Response

from backupvault.core.deps import ContainerDep
from backupvault.orgs.access import CallerDep
from backupvault.servers import service
from backupvault.servers.models import Server
from backupvault.servers.schemas import InstallCommand, ServerCreate, ServerOut, ServerUpdate

router = APIRouter(prefix="/api/v1/servers", tags=["servers"])


class ServerCreated(ServerOut):
    install: InstallCommand


@router.get("", response_model=list[ServerOut], summary="The organization's servers")
async def list_servers(org_id: uuid.UUID, caller: CallerDep) -> list[ServerOut]:
    return await service.list_out(caller.session, await caller.in_org(org_id))


@router.post(
    "",
    response_model=ServerCreated,
    status_code=201,
    summary="Register a server (admins) and get its one-time agent install command",
)
async def create_server(
    body: ServerCreate, caller: CallerDep, container: ContainerDep
) -> ServerCreated:
    m = await caller.in_org(body.org_id)
    server, command = await service.create(container, caller.session, m, body)
    out = await service.get_out(caller.session, m, server.id)
    return ServerCreated(**out.model_dump(), install=command)


@router.get("/{server_id}", response_model=ServerOut, summary="One server")
async def get_server(server_id: uuid.UUID, caller: CallerDep) -> ServerOut:
    m = await caller.for_row(Server, server_id)
    return await service.get_out(caller.session, m, server_id)


@router.patch("/{server_id}", response_model=ServerOut, summary="Rename, relabel (admins)")
async def update_server(server_id: uuid.UUID, body: ServerUpdate, caller: CallerDep) -> ServerOut:
    m = await caller.for_row(Server, server_id)
    await service.update(caller.session, m, server_id, body)
    return await service.get_out(caller.session, m, server_id)


@router.post(
    "/{server_id}/install-command",
    response_model=InstallCommand,
    summary="A fresh one-line agent install command; the old credential stops working (admins)",
)
async def install_command(
    server_id: uuid.UUID, caller: CallerDep, container: ContainerDep
) -> InstallCommand:
    m = await caller.for_row(Server, server_id)
    return await service.reenroll(container, caller.session, m, server_id)


@router.delete("/{server_id}", status_code=204, summary="Remove a server (admins)")
async def delete_server(server_id: uuid.UUID, caller: CallerDep) -> Response:
    m = await caller.for_row(Server, server_id)
    await service.delete(caller.session, m, server_id)
    return Response(status_code=204)

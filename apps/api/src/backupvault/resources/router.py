from __future__ import annotations

import uuid

from fastapi import APIRouter, Response

from backupvault.core.deps import ContainerDep
from backupvault.orgs.access import CallerDep
from backupvault.resources import service
from backupvault.resources.models import DbConnection, FileSource
from backupvault.resources.schemas import (
    ConnectionCreate,
    ConnectionOut,
    ConnectionUpdate,
    SourceCreate,
    SourceOut,
    SourceUpdate,
)

router = APIRouter(prefix="/api/v1", tags=["resources"])


@router.get("/connections", response_model=list[ConnectionOut], summary="Database connections")
async def list_connections(org_id: uuid.UUID, caller: CallerDep) -> list[ConnectionOut]:
    return await service.list_connections(caller.session, await caller.in_org(org_id))


@router.post(
    "/connections", response_model=ConnectionOut, status_code=201, summary="Connect a database"
)
async def create_connection(
    body: ConnectionCreate, caller: CallerDep, container: ContainerDep
) -> ConnectionOut:
    m = await caller.in_org(body.org_id)
    c = await service.create_connection(container, caller.session, m, body)
    return await service.check_connection(container, caller.session, m, c.id)


@router.get("/connections/{cid}", response_model=ConnectionOut, summary="One connection")
async def get_connection(cid: uuid.UUID, caller: CallerDep) -> ConnectionOut:
    m = await caller.for_row(DbConnection, cid)
    return await service.get_connection_out(caller.session, m, cid)


@router.patch("/connections/{cid}", response_model=ConnectionOut, summary="Edit a connection")
async def update_connection(
    cid: uuid.UUID, body: ConnectionUpdate, caller: CallerDep, container: ContainerDep
) -> ConnectionOut:
    m = await caller.for_row(DbConnection, cid)
    await service.update_connection(container, caller.session, m, cid, body)
    return await service.get_connection_out(caller.session, m, cid)


@router.post(
    "/connections/{cid}/check",
    response_model=ConnectionOut,
    summary="Connect through the agent now",
)
async def check_connection(
    cid: uuid.UUID, caller: CallerDep, container: ContainerDep
) -> ConnectionOut:
    m = await caller.for_row(DbConnection, cid)
    return await service.check_connection(container, caller.session, m, cid)


@router.delete("/connections/{cid}", status_code=204, summary="Delete a connection")
async def delete_connection(cid: uuid.UUID, caller: CallerDep) -> Response:
    m = await caller.for_row(DbConnection, cid)
    await service.delete_connection(caller.session, m, cid)
    return Response(status_code=204)


@router.get("/sources", response_model=list[SourceOut], summary="File backup sources")
async def list_sources(org_id: uuid.UUID, caller: CallerDep) -> list[SourceOut]:
    return await service.list_sources(caller.session, await caller.in_org(org_id))


@router.post("/sources", response_model=SourceOut, status_code=201, summary="Add a file source")
async def create_source(body: SourceCreate, caller: CallerDep) -> SourceOut:
    m = await caller.in_org(body.org_id)
    s = await service.create_source(caller.session, m, body)
    return await service.get_source_out(caller.session, m, s.id)


@router.get("/sources/{sid}", response_model=SourceOut, summary="One file source")
async def get_source(sid: uuid.UUID, caller: CallerDep) -> SourceOut:
    m = await caller.for_row(FileSource, sid)
    return await service.get_source_out(caller.session, m, sid)


@router.patch("/sources/{sid}", response_model=SourceOut, summary="Edit a file source")
async def update_source(sid: uuid.UUID, body: SourceUpdate, caller: CallerDep) -> SourceOut:
    m = await caller.for_row(FileSource, sid)
    await service.update_source(caller.session, m, sid, body)
    return await service.get_source_out(caller.session, m, sid)


@router.delete("/sources/{sid}", status_code=204, summary="Delete a file source")
async def delete_source(sid: uuid.UUID, caller: CallerDep) -> Response:
    m = await caller.for_row(FileSource, sid)
    await service.delete_source(caller.session, m, sid)
    return Response(status_code=204)

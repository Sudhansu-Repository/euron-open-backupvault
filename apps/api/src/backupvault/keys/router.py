from __future__ import annotations

import uuid

from fastapi import APIRouter

from backupvault.core.deps import ContainerDep
from backupvault.keys import service
from backupvault.keys.models import EncryptionKey
from backupvault.keys.schemas import CustodyCheck, CustodyResult, KeyCreate, KeyOut, RecoveryKeyOut
from backupvault.orgs.access import CallerDep

router = APIRouter(prefix="/api/v1/keys", tags=["encryption keys"])


@router.get("", response_model=list[KeyOut], summary="Encryption keys (never the key material)")
async def list_keys(org_id: uuid.UUID, caller: CallerDep) -> list[KeyOut]:
    return await service.list_out(caller.session, await caller.in_org(org_id))


@router.post("", response_model=KeyOut, status_code=201, summary="Create a key (admins)")
async def create_key(body: KeyCreate, caller: CallerDep, container: ContainerDep) -> KeyOut:
    return await service.create(container, caller.session, await caller.in_org(body.org_id), body)


@router.post(
    "/{key_id}/rotate",
    response_model=KeyOut,
    summary="Rotate: a new version takes over, the old one is kept for restores (admins)",
)
async def rotate_key(key_id: uuid.UUID, caller: CallerDep, container: ContainerDep) -> KeyOut:
    m = await caller.for_row(EncryptionKey, key_id)
    return await service.rotate(container, caller.session, m, key_id)


@router.post(
    "/{key_id}/export",
    response_model=RecoveryKeyOut,
    summary="Show the recovery key once (admins, audited)",
)
async def export_key(
    key_id: uuid.UUID, caller: CallerDep, container: ContainerDep
) -> RecoveryKeyOut:
    m = await caller.for_row(EncryptionKey, key_id)
    return await service.export_recovery(container, caller.session, m, key_id)


@router.post(
    "/{key_id}/verify-custody",
    response_model=CustodyResult,
    summary="Prove you hold the recovery key: it must open a real backup (admins)",
)
async def verify_custody(
    key_id: uuid.UUID, body: CustodyCheck, caller: CallerDep, container: ContainerDep
) -> CustodyResult:
    m = await caller.for_row(EncryptionKey, key_id)
    return await service.verify_custody(container, caller.session, m, key_id, body.recovery_key)

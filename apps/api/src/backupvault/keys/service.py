"""Encryption keys: creating, rotating, exporting the recovery key and proving its custody.

The recovery key (a key-encryption key) is sealed at rest and wraps the per-run data keys.
It leaves the system only through ``export_recovery``, one audited call that shows it once.
``verify_custody`` closes the loop: the operator types the recovery key they wrote down,
and BackupVault checks that it actually opens a real backup's data key. Only then does the
Recovery Readiness Score count the key as recoverable.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import uuid
from datetime import UTC, datetime
from typing import Any, cast

from sqlalchemy import CursorResult, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from backupvault.audit.service import record
from backupvault.core.container import Container
from backupvault.core.errors import ConflictError, UnprocessableError
from backupvault.core.scope import ScopedRepository
from backupvault.jobs.models import BackupJob
from backupvault.keys import vaultfmt
from backupvault.keys.models import EncryptionKey
from backupvault.keys.schemas import CustodyResult, KeyCreate, KeyOut, RecoveryKeyOut
from backupvault.orgs.access import Member
from backupvault.runs.models import BackupRun


class KeyRepository(ScopedRepository[EncryptionKey]):
    model = EncryptionKey
    noun = "Encryption key"


def _context(key_id: uuid.UUID) -> str:
    return f"encryption_key:{key_id}"


async def open_kek(container: Container, key: EncryptionKey) -> bytes:
    return base64.b64decode(await container.sealer.open(key.kek_sealed, _context(key.id)))


async def new_data_key(container: Container, key: EncryptionKey) -> tuple[bytes, bytes]:
    """A fresh data key and its wrapping under ``key`` (what the artifact header stores)."""
    kek = await open_kek(container, key)
    dek = vaultfmt.new_key()
    return dek, vaultfmt.wrap_dek(kek, dek, str(key.id))


async def unwrap_for_run(container: Container, key: EncryptionKey, wrapped: bytes) -> bytes:
    return vaultfmt.unwrap_dek(await open_kek(container, key), wrapped, str(key.id))


async def _create_row(
    container: Container, session: AsyncSession, m: Member, name: str, version: int
) -> EncryptionKey:
    kek = vaultfmt.new_key()
    key = EncryptionKey(
        id=uuid.uuid4(),
        org_id=m.org_id,
        name=name,
        version=version,
        status="active",
        fingerprint=hashlib.sha256(kek).hexdigest()[:16],
        created_by=m.user_id,
        kek_sealed=b"",
    )
    key.kek_sealed = await container.sealer.seal(base64.b64encode(kek).decode(), _context(key.id))
    KeyRepository(session, m.scope).add(key)
    return key


async def _out(session: AsyncSession, m: Member, keys: list[EncryptionKey]) -> list[KeyOut]:
    ids = [k.id for k in keys]
    jobs = {
        k: int(v)
        for k, v in (
            await session.execute(
                select(BackupJob.key_id, func.count())
                .where(BackupJob.org_id == m.org_id, BackupJob.key_id.in_(ids))
                .group_by(BackupJob.key_id)
            )
        ).tuples()
    }
    runs = {
        k: int(v)
        for k, v in (
            await session.execute(
                select(BackupRun.key_id, func.count())
                .where(BackupRun.org_id == m.org_id, BackupRun.key_id.in_(ids))
                .group_by(BackupRun.key_id)
            )
        ).tuples()
    }
    return [
        KeyOut(
            id=k.id,
            org_id=k.org_id,
            name=k.name,
            version=k.version,
            status=k.status,
            fingerprint=k.fingerprint,
            created_at=k.created_at,
            retired_at=k.retired_at,
            recovery_exported_at=k.recovery_exported_at,
            recovery_exports=k.recovery_exports,
            recovery_verified_at=k.recovery_verified_at,
            jobs=int(jobs.get(k.id, 0)),
            runs=int(runs.get(k.id, 0)),
        )
        for k in keys
    ]


async def list_out(session: AsyncSession, m: Member) -> list[KeyOut]:
    keys = await KeyRepository(session, m.scope).all(
        order_by=[EncryptionKey.name, EncryptionKey.version.desc()]
    )
    return await _out(session, m, keys)


async def get_out(session: AsyncSession, m: Member, key_id: uuid.UUID) -> KeyOut:
    key = await KeyRepository(session, m.scope).require(key_id)
    return (await _out(session, m, [key]))[0]


async def create(container: Container, session: AsyncSession, m: Member, body: KeyCreate) -> KeyOut:
    m.require("admin", "Creating an encryption key")
    repo = KeyRepository(session, m.scope)
    if await repo.all(EncryptionKey.name == body.name):
        raise ConflictError("A key with this name already exists", code="name_taken")
    key = await _create_row(container, session, m, body.name, 1)
    record(
        session,
        m.actor,
        "key.created",
        target_type="key",
        target_id=key.id,
        org_id=m.org_id,
        name=key.name,
        fingerprint=key.fingerprint,
    )
    await session.commit()
    return (await _out(session, m, [key]))[0]


async def rotate(
    container: Container, session: AsyncSession, m: Member, key_id: uuid.UUID
) -> KeyOut:
    """A new version becomes the key every job uses from now on. The old version is
    retired but kept: backups made under it still need it to be restored."""
    m.require("admin", "Rotating an encryption key")
    repo = KeyRepository(session, m.scope)
    old = await repo.require(key_id, lock=True)
    if old.status != "active":
        raise ConflictError("Only the active version of a key can be rotated", code="not_active")
    new = await _create_row(container, session, m, old.name, old.version + 1)
    old.status, old.retired_at = "retired", datetime.now(UTC)
    await session.flush()
    moved = cast(
        "CursorResult[Any]",
        await session.execute(
            update(BackupJob)
            .where(BackupJob.org_id == m.org_id, BackupJob.key_id == old.id)
            .values(key_id=new.id)
        ),
    ).rowcount
    record(
        session,
        m.actor,
        "key.rotated",
        target_type="key",
        target_id=new.id,
        org_id=m.org_id,
        name=new.name,
        from_version=old.version,
        to_version=new.version,
        jobs_moved=int(moved or 0),
    )
    await session.commit()
    return (await _out(session, m, [new]))[0]


async def export_recovery(
    container: Container, session: AsyncSession, m: Member, key_id: uuid.UUID
) -> RecoveryKeyOut:
    m.require("admin", "Exporting a recovery key")
    key = await KeyRepository(session, m.scope).require(key_id, lock=True)
    text = vaultfmt.format_recovery_key(await open_kek(container, key), str(key.id))
    key.recovery_exported_at = datetime.now(UTC)
    key.recovery_exports += 1
    record(
        session,
        m.actor,
        "key.exported",
        target_type="key",
        target_id=key.id,
        org_id=m.org_id,
        name=key.name,
        version=key.version,
        fingerprint=key.fingerprint,
    )
    await session.commit()
    return RecoveryKeyOut(
        recovery_key=text,
        key_id=key.id,
        fingerprint=key.fingerprint,
        instructions=(
            "Store this somewhere that survives the loss of this server: a password manager "
            "and a printed copy in a safe. Without it, backups made under this key cannot be "
            "opened by anyone, including us. Then prove you hold it: paste it into 'Verify "
            "custody'. To restore without BackupVault, run backupvault-restore with the "
            "artifact and this key."
        ),
    )


async def verify_custody(
    container: Container, session: AsyncSession, m: Member, key_id: uuid.UUID, text: str
) -> CustodyResult:
    """Check a typed recovery key against the real key and, when a backup exists, against
    that backup's wrapped data key. Only a match marks the key as proven."""
    m.require("admin", "Verifying a recovery key")
    key = await KeyRepository(session, m.scope).require(key_id, lock=True)
    try:
        typed = vaultfmt.parse_recovery_key(text)
    except ValueError as exc:
        raise UnprocessableError(str(exc), code="bad_recovery_key") from exc
    real = await open_kek(container, key)
    if not hmac.compare_digest(typed, real):
        record(
            session,
            m.actor,
            "key.custody_failed",
            target_type="key",
            target_id=key.id,
            org_id=m.org_id,
            name=key.name,
        )
        await session.commit()
        raise UnprocessableError(
            "That recovery key does not match this key. Check you copied the right version "
            "and every character.",
            code="recovery_key_mismatch",
        )
    run = await session.scalar(
        select(BackupRun)
        .where(
            BackupRun.org_id == m.org_id,
            BackupRun.key_id == key.id,
            BackupRun.wrapped_dek.is_not(None),
            BackupRun.status.in_(("succeeded", "partial")),
        )
        .order_by(BackupRun.finished_at.desc())
        .limit(1)
    )
    proven: uuid.UUID | None = None
    detail = (
        "The recovery key matches. No backup has used this key yet, "
        "so it was compared with the key itself."
    )
    if run is not None and run.wrapped_dek is not None:
        # The typed key, not the stored one, opens the real backup's data key.
        vaultfmt.unwrap_dek(typed, run.wrapped_dek, str(key.id))
        proven = run.id
        detail = "The recovery key you typed opened the data key of a real backup."
    key.recovery_verified_at = datetime.now(UTC)
    record(
        session,
        m.actor,
        "key.custody_verified",
        target_type="key",
        target_id=key.id,
        org_id=m.org_id,
        name=key.name,
        proven_on_run=proven,
    )
    await session.commit()
    return CustodyResult(ok=True, proven_on_run_id=proven, detail=detail)

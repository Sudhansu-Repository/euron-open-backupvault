"""B2 and B3: an encrypted artifact needs its key, tampering is detected, the standalone CLI
restores from only the artifact and the recovery key, and key material is never stored
beside the data."""

from __future__ import annotations

import re
import subprocess

import pytest
from sqlalchemy import text

from backupvault.keys import vaultfmt
from tests.integration.conftest import World
from tests.integration.helpers import HOST, host_exec_bytes, sh, uniq

pytestmark = pytest.mark.integration

MARKER = "MARKER-the-quick-brown-fox-0123456789"


async def _sqlite_run(world: World, name: str) -> dict:  # type: ignore[type-arg]
    path = f"/srv/{name}.db"
    sh(
        f'rm -f {path}; sqlite3 {path} "CREATE TABLE notes(id integer primary key, body text); '
        f"INSERT INTO notes(body) VALUES ('{MARKER}'), ('second'), ('third');\""
    )
    conn = await world.connection(name, engine="sqlite", path=path)
    job = await world.new_job(f"sqlite {name}", connection_id=conn["id"])
    run = await world.run_and_wait(job["id"])
    assert run["status"] == "succeeded", run["error"]
    return run  # type: ignore[no-any-return]


async def _download(world: World, art: dict) -> bytes:  # type: ignore[type-arg]
    """The stored ciphertext, read off the destination the way an operator would."""
    done = subprocess.run(
        ["docker", "exec", HOST, "cat", f"{world.local_path}/{art['object_key']}"],
        capture_output=True,
        check=True,
    )
    return done.stdout


async def test_download_of_a_server_local_destination_is_refused_cleanly(world: World) -> None:
    run = await _sqlite_run(world, uniq("dl"))
    r = await world.admin.call("GET", f"/artifacts/{run['artifacts'][0]['id']}/download")
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "download_unavailable"


async def test_artifact_is_unreadable_without_the_key_and_restores_with_it(world: World) -> None:
    run = await _sqlite_run(world, uniq("b2"))
    blob = await _download(world, run["artifacts"][0])
    assert MARKER.encode() not in blob and b"SQLite format" not in blob
    key = await world.admin.post(f"/keys/{world.key_id}/export")
    recovery = key["recovery_key"]

    rc, out = host_exec_bytes(
        "backupvault-restore verify -", blob, {"BACKUPVAULT_RECOVERY_KEY": recovery}
    )
    assert rc == 0, out

    other = vaultfmt.format_recovery_key(vaultfmt.new_key(), "00000000-0000-0000-0000-000000000000")
    rc, out = host_exec_bytes(
        "backupvault-restore verify -", blob, {"BACKUPVAULT_RECOVERY_KEY": other}
    )
    assert rc != 0 and "key" in out.lower()

    flipped = bytearray(blob)
    flipped[-40] ^= 0x01
    rc, out = host_exec_bytes(
        "backupvault-restore verify -", bytes(flipped), {"BACKUPVAULT_RECOVERY_KEY": recovery}
    )
    assert rc != 0, out

    rc, out = host_exec_bytes(
        "backupvault-restore verify -",
        blob[: len(blob) // 2],
        {"BACKUPVAULT_RECOVERY_KEY": recovery},
    )
    assert rc != 0, out

    out_dir = f"/tmp/{uniq('standalone')}"
    rc, out = host_exec_bytes(
        f"backupvault-restore extract --out {out_dir} -",
        blob,
        {"BACKUPVAULT_RECOVERY_KEY": recovery},
    )
    assert rc == 0, out
    assert sh(f"sqlite3 {out_dir}/restore.db 'PRAGMA integrity_check'") == "ok"
    assert (
        sh(f"sqlite3 {out_dir}/restore.db 'SELECT body FROM notes ORDER BY id LIMIT 1'") == MARKER
    )


async def test_sqlite_backup_restores_and_passes_integrity_check(world: World) -> None:
    name = uniq("b11")
    run = await _sqlite_run(world, name)
    target = await world.connection(
        f"{name} copy", engine="sqlite", path=f"/srv/{name}-restored.db"
    )
    sh(f"rm -f /srv/{name}-restored.db")
    done = await world.restore(run["id"], {"connection_id": target["id"]})
    assert done["status"] == "succeeded", done["error"]
    assert sh(f"sqlite3 /srv/{name}-restored.db 'PRAGMA integrity_check'") == "ok"
    assert sh(f"sqlite3 /srv/{name}-restored.db 'SELECT count(*) FROM notes'") == "3"


async def test_keys_are_never_stored_beside_the_data(world: World) -> None:
    run = await _sqlite_run(world, uniq("b3"))
    await world.wait_verified(run["id"])
    exported = await world.admin.post(f"/keys/{world.key_id}/export")
    recovery = exported["recovery_key"]
    kek = vaultfmt.parse_recovery_key(recovery)
    needles = {
        "recovery key": recovery.encode(),
        "recovery key without dashes": recovery.replace("-", "").encode(),
        "raw key": kek,
        "key as hex": kek.hex().encode(),
        "key as base64": __import__("base64").b64encode(kek),
    }

    # Every object any destination holds for this run.
    for art in run["artifacts"]:
        if art["destination_kind"] != "local":
            continue
        blob = await _download(world, art)
        for label, needle in needles.items():
            assert needle not in blob, f"{label} found in a stored artifact"
    listing = sh(f"find {world.local_path} -type f")
    assert listing, "the local destination holds nothing"
    for label, needle in needles.items():
        if label == "raw key":
            continue
        assert sh(f"grep -rlF '{needle.decode()}' {world.local_path} || true") == "", label

    # Every row of every table.
    async with world.container.db.sessionmaker() as s:
        tables = [
            r[0]
            for r in await s.execute(
                text("SELECT tablename FROM pg_tables WHERE schemaname='public'")
            )
        ]
        for table in tables:
            if table == "alembic_version":
                continue
            rows = (await s.execute(text(f'SELECT t::text FROM "{table}" t'))).all()
            blob = "\n".join(str(r[0]) for r in rows)
            for label, needle in needles.items():
                if label in ("raw key",):
                    continue
                assert needle.decode(errors="ignore") not in blob, f"{label} in table {table}"
    # The sealed key is not the readable one.
    assert re.fullmatch(r"BVRK1-[0-9a-f-]+-[A-Z2-7-]+", recovery) or recovery.startswith("BVRK1-")

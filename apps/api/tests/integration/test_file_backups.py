"""B10: file backups keep include/exclude, symlinks, permissions and mtimes, chain
incrementally, restore single paths and restore as of an earlier time."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime

import pytest

from tests.integration.conftest import World
from tests.integration.helpers import sh, uniq

pytestmark = pytest.mark.integration


def _tree(root: str) -> str:
    return sh(
        f"cd {root} && find . -printf '%p %y %m %s %T@ %l\\n' | sort && "
        "find . -type f | sort | xargs -r sha256sum"
    )


async def test_file_backup_incremental_restore(world: World) -> None:
    name = uniq("b10")
    root = f"/srv/{name}"
    sh(
        f"rm -rf {root} && mkdir -p {root}/app/sub {root}/logs && "
        f"echo one > {root}/app/a.txt && echo two > {root}/app/sub/b.txt && "
        f"echo secret > {root}/app/secret.key && chmod 600 {root}/app/secret.key && "
        f"echo noisy > {root}/logs/x.log && echo keep > {root}/app/keep.cfg && "
        f"ln -s a.txt {root}/app/link && touch -d '2024-01-02 03:04:05' {root}/app/a.txt"
    )
    source = await world.operator.post(
        "/sources",
        {
            "org_id": world.org_id,
            "server_id": world.server_id,
            "name": f"src {name}",
            "paths": [root],
            "exclude": ["logs", "**/*.key"],
        },
    )
    job = await world.new_job(f"b10 {name}", source_id=source["id"], mode="incremental")

    first = await world.run_and_wait(job["id"])
    assert first["status"] == "succeeded", first["error"]
    entries = await world.admin.get(f"/runs/{first['id']}/entries")
    paths = [e["path"] for e in entries["entries"]]
    assert not any("logs" in p or p.endswith(".key") for p in paths), paths
    assert any(p.endswith("a.txt") for p in paths) and any(p.endswith("link") for p in paths)
    between = datetime.now(UTC)
    await asyncio.sleep(1.2)

    sh(
        f"echo changed >> {root}/app/a.txt && rm {root}/app/sub/b.txt && "
        f"echo three > {root}/app/new.txt && chmod 640 {root}/app/keep.cfg"
    )
    second = await world.run_and_wait(job["id"])
    assert second["status"] == "succeeded", second["error"]
    assert second["base_run_id"] == first["id"]
    assert second["stored_bytes"] < first["stored_bytes"] + 10_000

    # Restore the latest backup next to the original and compare the trees.
    latest = f"/tmp/{name}-latest"
    sh(f"rm -rf {latest}")
    done = await world.restore(second["id"], {"server_id": world.server_id, "path": latest})
    assert done["status"] == "succeeded", done["error"]
    restored_root = sh(f"find {latest} -type d -name app | head -1")
    assert restored_root, sh(f"find {latest} | head -30")
    base = restored_root.rsplit("/app", 1)[0]
    expected = {
        "a": sh(f"cat {root}/app/a.txt"),
        "link": sh(f"readlink {root}/app/link"),
        "mode_keep": sh(f"stat -c %a {root}/app/keep.cfg"),
    }
    assert sh(f"cat {base}/app/a.txt") == expected["a"] == "one\nchanged"
    assert sh(f"readlink {base}/app/link") == expected["link"] == "a.txt"
    assert sh(f"stat -c %a {base}/app/keep.cfg") == expected["mode_keep"] == "640"
    assert sh(f"cat {base}/app/new.txt") == "three"
    assert sh(f"test -e {base}/app/sub/b.txt && echo yes || echo no") == "no"
    assert sh(f"test -e {base}/logs && echo yes || echo no") == "no"
    assert sh(f"test -e {base}/app/secret.key && echo yes || echo no") == "no"

    # As of a moment between the two backups, the first state comes back.
    earlier = f"/tmp/{name}-earlier"
    sh(f"rm -rf {earlier}")
    plan = await world.operator.post(
        "/restores/plan",
        {
            "org_id": world.org_id,
            "job_id": job["id"],
            "at": between.isoformat(),
            "target": {"server_id": world.server_id, "path": earlier},
        },
    )
    assert plan["run_id"] == first["id"]
    assert any("full source path" in w for w in plan["plan"]["warnings"])
    assert (
        "no point in time" not in plan["plan"]["note"]
        and "after that backup" in plan["plan"]["note"]
    )
    assert (await world.execute_restore(plan))["status"] == "succeeded"
    ebase = sh(f"find {earlier} -type d -name app | head -1").rsplit("/app", 1)[0]
    assert sh(f"cat {ebase}/app/a.txt") == "one"
    assert sh(f"cat {ebase}/app/sub/b.txt") == "two"
    assert sh(f"test -e {ebase}/app/new.txt && echo yes || echo no") == "no"
    assert sh(f"stat -c %Y {ebase}/app/a.txt") == str(
        int(datetime(2024, 1, 2, 3, 4, 5, tzinfo=UTC).timestamp())
    )

    # One file only.
    single = f"/tmp/{name}-single"
    sh(f"rm -rf {single}")
    only = next(p for p in paths if p.endswith("new.txt") or p.endswith("a.txt"))
    done = await world.restore(
        second["id"], {"server_id": world.server_id, "path": single}, paths=[only]
    )
    assert done["status"] == "succeeded", done["error"]
    assert sh(f"find {single} -type f | wc -l") == "1"

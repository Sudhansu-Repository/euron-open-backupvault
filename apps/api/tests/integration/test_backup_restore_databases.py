"""B1: back up PostgreSQL and MySQL, destroy the source data, restore into a different
instance, and the restored rows equal the originals."""

from __future__ import annotations

import pytest

from tests.integration.conftest import World
from tests.integration.helpers import MYSQL_SOURCE, MYSQL_TARGET, PG_SOURCE, PG_TARGET, my, pg, uniq

pytestmark = pytest.mark.integration


async def test_postgresql_backup_restores_into_another_instance(world: World) -> None:
    db = uniq("b1pg")
    pg(PG_SOURCE, "postgres", f"CREATE DATABASE {db}")
    pg(PG_SOURCE, db, "CREATE TABLE items(id int primary key, name text, qty numeric)")
    pg(
        PG_SOURCE,
        db,
        "INSERT INTO items SELECT g, 'item ' || g, g * 1.5 FROM generate_series(1, 500) g",
    )
    before = pg(PG_SOURCE, db, "SELECT md5(string_agg(i::text, ',' ORDER BY id)) FROM items i")

    conn = await world.connection(
        f"pg {db}", engine="postgresql", host="pg-source", port=5432, database=db,
        username=PG_SOURCE["user"], password=PG_SOURCE["password"],
    )  # fmt: skip
    job = await world.new_job(f"b1 {db}", connection_id=conn["id"])
    run = await world.run_and_wait(job["id"])
    assert run["status"] == "succeeded", run["error"]
    assert run["stored_bytes"] and run["stored_bytes"] > 0

    pg(PG_SOURCE, "postgres", f"DROP DATABASE {db} WITH (FORCE)")  # destroy the source

    target_db = uniq("b1pgr")
    target = await world.connection(
        f"pg target {target_db}", engine="postgresql", host="pg-target", port=5432,
        database=target_db, username=PG_TARGET["user"], password=PG_TARGET["password"],
    )  # fmt: skip
    restore = await world.restore(run["id"], {"connection_id": target["id"]})
    assert restore["status"] == "succeeded", restore["error"]
    after = pg(
        PG_TARGET, target_db, "SELECT md5(string_agg(i::text, ',' ORDER BY id)) FROM items i"
    )
    assert after == before
    assert pg(PG_TARGET, target_db, "SELECT count(*) FROM items") == "500"


async def test_mysql_backup_restores_into_another_instance(world: World) -> None:
    db = uniq("b1my")
    my(MYSQL_SOURCE, "", f"CREATE DATABASE {db}")
    my(
        MYSQL_SOURCE,
        db,
        "CREATE TABLE items(id int primary key, name varchar(40), qty decimal(10,2))",
    )
    my(
        MYSQL_SOURCE,
        db,
        "INSERT INTO items SELECT n, CONCAT('item ', n), n * 1.5 FROM "
        "(SELECT a.N + b.N * 10 + c.N * 100 + 1 AS n FROM "
        "(SELECT 0 AS N UNION SELECT 1 UNION SELECT 2 UNION SELECT 3 UNION SELECT 4 UNION SELECT 5 "
        "UNION SELECT 6 UNION SELECT 7 UNION SELECT 8 UNION SELECT 9) a, "
        "(SELECT 0 AS N UNION SELECT 1 UNION SELECT 2 UNION SELECT 3 UNION SELECT 4 UNION SELECT 5 "
        "UNION SELECT 6 UNION SELECT 7 UNION SELECT 8 UNION SELECT 9) b, "
        "(SELECT 0 AS N UNION SELECT 1 UNION SELECT 2 UNION SELECT 3 UNION SELECT 4) c) t",
    )
    before = my(MYSQL_SOURCE, db, "SELECT COUNT(*), SUM(qty), MAX(name) FROM items")

    conn = await world.connection(
        f"my {db}", engine="mysql", host="mysql-source", port=3306, database=db,
        username=MYSQL_SOURCE["user"], password=MYSQL_SOURCE["password"],
    )  # fmt: skip
    job = await world.new_job(f"b1 {db}", connection_id=conn["id"])
    run = await world.run_and_wait(job["id"])
    assert run["status"] == "succeeded", run["error"]

    my(MYSQL_SOURCE, "", f"DROP DATABASE {db}")

    target_db = uniq("b1myr")
    target = await world.connection(
        f"my target {target_db}", engine="mysql", host="mysql-target", port=3306,
        database=target_db, username=MYSQL_TARGET["user"], password=MYSQL_TARGET["password"],
    )  # fmt: skip
    restore = await world.restore(run["id"], {"connection_id": target["id"]})
    assert restore["status"] == "succeeded", restore["error"]
    assert my(MYSQL_TARGET, target_db, "SELECT COUNT(*), SUM(qty), MAX(name) FROM items") == before

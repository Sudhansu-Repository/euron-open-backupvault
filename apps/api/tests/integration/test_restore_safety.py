"""B5: a restore into a non-empty target is refused unless confirmed, and a destructive
restore needs the typed phrase."""

from __future__ import annotations

import pytest

from tests.integration.conftest import World
from tests.integration.helpers import PG_SOURCE, PG_TARGET, pg, uniq

pytestmark = pytest.mark.integration


async def test_restore_refuses_non_empty_target(world: World) -> None:
    db = uniq("b5")
    pg(PG_SOURCE, "postgres", f"CREATE DATABASE {db}")
    pg(PG_SOURCE, db, "CREATE TABLE t(id int primary key, v text)")
    pg(PG_SOURCE, db, "INSERT INTO t VALUES (1,'one'),(2,'two')")
    conn = await world.connection(
        f"src {db}", engine="postgresql", host="pg-source", port=5432, database=db,
        username=PG_SOURCE["user"], password=PG_SOURCE["password"],
    )  # fmt: skip
    job = await world.new_job(f"b5 {db}", connection_id=conn["id"])
    run = await world.run_and_wait(job["id"])
    assert run["status"] == "succeeded", run["error"]

    target_db = uniq("b5t")
    pg(PG_TARGET, "postgres", f"CREATE DATABASE {target_db}")
    pg(PG_TARGET, target_db, "CREATE TABLE precious(id int)")
    pg(PG_TARGET, target_db, "INSERT INTO precious VALUES (42)")
    target = await world.connection(
        f"tgt {target_db}", engine="postgresql", host="pg-target", port=5432,
        database=target_db, username=PG_TARGET["user"], password=PG_TARGET["password"],
    )  # fmt: skip

    plan = await world.operator.post(
        "/restores/plan",
        {"org_id": world.org_id, "run_id": run["id"], "target": {"connection_id": target["id"]}},
    )
    assert plan["plan"]["target_empty"] is False
    phrase = plan["plan"]["confirm_phrase"]
    execute = f"/restores/{plan['id']}/execute"

    refused = await world.operator.call(
        "POST", execute, json={"plan_hash": plan["plan_hash"], "overwrite": False}
    )
    assert refused.status_code in (409, 422), refused.text
    wrong = await world.operator.call(
        "POST",
        execute,
        json={"plan_hash": plan["plan_hash"], "overwrite": True, "confirm_text": "yes"},
    )
    assert wrong.status_code in (409, 422), wrong.text
    stale = await world.operator.call(
        "POST", execute, json={"plan_hash": "0" * 64, "overwrite": True, "confirm_text": phrase}
    )
    assert stale.status_code in (409, 422), stale.text
    # Nothing was touched by the refusals.
    assert pg(PG_TARGET, target_db, "SELECT v FROM (SELECT id::text v FROM precious) x") == "42"

    done = await world.execute_restore(plan, overwrite=True)
    assert done["status"] == "succeeded", done["error"]
    assert pg(PG_TARGET, target_db, "SELECT count(*) FROM t") == "2"


async def test_selected_tables_restore_with_their_indexes_and_constraints(world: World) -> None:
    db = uniq("tbl")
    pg(PG_SOURCE, "postgres", f"CREATE DATABASE {db}")
    pg(PG_SOURCE, db, "CREATE SCHEMA sales")
    pg(PG_SOURCE, db, "CREATE TABLE sales.orders(id serial primary key, sku text unique, qty int)")
    pg(PG_SOURCE, db, "CREATE INDEX orders_qty ON sales.orders(qty)")
    pg(PG_SOURCE, db, "INSERT INTO sales.orders(sku, qty) VALUES ('a',1),('b',2),('c',3)")
    pg(PG_SOURCE, db, "CREATE TABLE public.audit(id int primary key, note text)")
    pg(PG_SOURCE, db, "INSERT INTO public.audit VALUES (1,'x')")
    conn = await world.connection(
        f"src {db}", engine="postgresql", host="pg-source", port=5432, database=db,
        username=PG_SOURCE["user"], password=PG_SOURCE["password"],
    )  # fmt: skip
    job = await world.new_job(f"tables {db}", connection_id=conn["id"])
    run = await world.run_and_wait(job["id"])
    assert run["status"] == "succeeded", run["error"]

    target_db = uniq("tblt")
    pg(PG_TARGET, "postgres", f"CREATE DATABASE {target_db}")
    target = await world.connection(
        f"tgt {target_db}", engine="postgresql", host="pg-target", port=5432,
        database=target_db, username=PG_TARGET["user"], password=PG_TARGET["password"],
    )  # fmt: skip

    bare = await world.operator.call(
        "POST",
        "/restores/plan",
        json={
            "org_id": world.org_id, "run_id": run["id"], "tables": ["orders"],
            "target": {"connection_id": target["id"]},
        },
    )  # fmt: skip
    assert bare.status_code == 422, "a bare table name must be refused, schema.table is required"

    done = await world.restore(run["id"], {"connection_id": target["id"]}, tables=["sales.orders"])
    assert done["status"] == "succeeded", done["error"]
    assert pg(PG_TARGET, target_db, "SELECT count(*) FROM sales.orders") == "3"
    assert pg(PG_TARGET, target_db, "SELECT to_regclass('public.audit') IS NULL") == "t"
    indexes = pg(
        PG_TARGET, target_db,
        "SELECT string_agg(indexname, ',' ORDER BY indexname) FROM pg_indexes WHERE schemaname='sales'",
    )  # fmt: skip
    assert indexes == "orders_pkey,orders_qty,orders_sku_key"
    # The sequence came back too, so new rows continue after the restored ones.
    new_id = pg(PG_TARGET, target_db, "SELECT nextval('sales.orders_id_seq')")
    assert new_id == "4"

    missing = await world.restore(
        run["id"], {"connection_id": target["id"]}, overwrite=True, tables=["sales.nope"]
    )
    assert missing["status"] == "failed" and "not in this backup" in missing["error"]

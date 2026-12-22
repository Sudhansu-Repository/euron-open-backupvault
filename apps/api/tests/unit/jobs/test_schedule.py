from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError

from backupvault.jobs.schedule import in_window, next_run, valid_cron, valid_hhmm
from backupvault.jobs.schemas import JobCreate, RecoveryCheck, Schedule

T = datetime(2026, 11, 30, 10, 30, tzinfo=UTC)


def test_interval_and_cron_next_run() -> None:
    assert next_run("interval", 3600, None, T) == T + timedelta(hours=1)
    assert next_run("cron", None, "0 2 * * *", T) == datetime(2026, 12, 1, 2, 0, tzinfo=UTC)
    assert next_run("manual", None, None, T) is None


def test_a_window_pushes_the_run_to_the_next_opening() -> None:
    at = next_run("interval", 3600, None, T, "01:00", "05:00")
    assert at == datetime(2026, 12, 1, 1, 0, tzinfo=UTC)
    inside = next_run(
        "interval", 3600, None, datetime(2026, 11, 30, 2, 0, tzinfo=UTC), "01:00", "05:00"
    )
    assert inside == datetime(2026, 11, 30, 3, 0, tzinfo=UTC)


def test_a_window_may_cross_midnight() -> None:
    assert in_window(datetime(2026, 11, 30, 23, 30, tzinfo=UTC), "22:00", "04:00")
    assert in_window(datetime(2026, 11, 30, 3, 0, tzinfo=UTC), "22:00", "04:00")
    assert not in_window(datetime(2026, 11, 30, 12, 0, tzinfo=UTC), "22:00", "04:00")


def test_validators() -> None:
    assert valid_cron("*/15 * * * *") and not valid_cron("nonsense") and not valid_cron("* * *")
    assert valid_hhmm("05:30") and not valid_hhmm("25:00")


def test_schedule_schema_rules() -> None:
    assert Schedule(kind="interval", every_s=3600).every_s == 3600
    for bad in (
        {"kind": "interval"}, {"kind": "interval", "every_s": 10}, {"kind": "cron", "cron": "nope"},
        {"kind": "cron", "cron": "0 2 * * *", "window_start": "01:00"},
    ):  # fmt: skip
        with pytest.raises(ValidationError):
            Schedule(**bad)  # type: ignore[arg-type]


def test_job_needs_exactly_one_resource_and_valid_checks() -> None:
    import uuid

    ok = {
        "org_id": uuid.uuid4(),
        "name": "j",
        "destination_ids": [uuid.uuid4()],
        "key_id": uuid.uuid4(),
    }
    with pytest.raises(ValidationError):
        JobCreate(**ok)  # type: ignore[arg-type]
    with pytest.raises(ValidationError):
        JobCreate(**ok, connection_id=uuid.uuid4(), source_id=uuid.uuid4())  # type: ignore[arg-type]
    with pytest.raises(ValidationError):
        JobCreate(**ok, connection_id=uuid.uuid4(), mode="incremental")  # type: ignore[arg-type]
    JobCreate(**ok, source_id=uuid.uuid4(), mode="incremental")  # type: ignore[arg-type]
    assert (
        RecoveryCheck(name="n", sql="SELECT count(*) FROM t;", expect="1").sql
        == "SELECT count(*) FROM t"
    )
    for bad in ("DROP TABLE t", "SELECT 1; DELETE FROM t", "DELETE FROM t"):
        with pytest.raises(ValidationError):
            RecoveryCheck(name="n", sql=bad, expect="1")

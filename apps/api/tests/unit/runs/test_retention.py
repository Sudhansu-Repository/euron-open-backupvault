"""Retention guarantees (acceptance criterion B4), tested as a pure function."""

import uuid
from datetime import UTC, datetime, timedelta

from backupvault.runs.retention import Candidate, Rule, evaluate

NOW = datetime(2026, 11, 30, 12, 0, tzinfo=UTC)


def runs(n: int, *, step: timedelta = timedelta(days=1), **kw: object) -> list[Candidate]:
    return [Candidate(uuid.uuid4(), NOW - step * i, **kw) for i in range(n)]  # type: ignore[arg-type]


def test_no_policy_keeps_everything() -> None:
    c = runs(5)
    d = evaluate(c, None, NOW)
    assert d.delete == set() and len(d.keep) == 5


def test_keep_last_deletes_the_rest() -> None:
    c = runs(10)
    d = evaluate(c, Rule(keep_last=3), NOW)
    assert d.keep.keys() == {x.run_id for x in c[:3]}
    assert d.delete == {x.run_id for x in c[3:]}


def test_never_deletes_a_protected_backup() -> None:
    c = runs(6)
    c[5] = Candidate(c[5].run_id, c[5].finished_at, protected=True)
    d = evaluate(c, Rule(keep_last=1), NOW)
    assert c[5].run_id in d.keep and d.keep[c[5].run_id] == "protected"


def test_never_deletes_the_newest_verified_backup() -> None:
    c = runs(6)
    c[4] = Candidate(c[4].run_id, c[4].finished_at, verified=True)
    d = evaluate(c, Rule(keep_last=1), NOW)
    assert c[4].run_id in d.keep
    assert c[5].run_id in d.delete


def test_max_age_never_overrides_the_guarantees() -> None:
    old = Candidate(uuid.uuid4(), NOW - timedelta(days=400), protected=True)
    verified = Candidate(uuid.uuid4(), NOW - timedelta(days=300), verified=True)
    doomed = Candidate(uuid.uuid4(), NOW - timedelta(days=350))
    d = evaluate([old, verified, doomed], Rule(keep_last=10, max_age_days=30), NOW)
    assert d.delete == {doomed.run_id}


def test_a_job_is_never_left_empty() -> None:
    c = runs(3, step=timedelta(days=100))
    d = evaluate(c, Rule(keep_last=0, max_age_days=1), NOW)
    assert len(d.keep) == 1 and d.delete == {x.run_id for x in c[1:]}


def test_daily_weekly_and_monthly_buckets() -> None:
    hourly = runs(48, step=timedelta(hours=1))
    d = evaluate(hourly, Rule(keep_daily=2), NOW)
    assert len(d.keep) == 2
    monthly = runs(40, step=timedelta(days=10))
    d = evaluate(monthly, Rule(keep_monthly=3), NOW)
    assert len(d.keep) == 3
    weekly = runs(60, step=timedelta(days=2))
    d = evaluate(weekly, Rule(keep_weekly=4), NOW)
    assert len(d.keep) == 4


def test_a_kept_incremental_keeps_its_whole_chain() -> None:
    full = Candidate(uuid.uuid4(), NOW - timedelta(days=5))
    inc1 = Candidate(uuid.uuid4(), NOW - timedelta(days=3), base_run_id=full.run_id)
    inc2 = Candidate(uuid.uuid4(), NOW - timedelta(days=1), base_run_id=inc1.run_id)
    other = Candidate(uuid.uuid4(), NOW - timedelta(days=9))
    d = evaluate([full, inc1, inc2, other], Rule(keep_last=1), NOW)
    assert {full.run_id, inc1.run_id, inc2.run_id} <= d.keep.keys()
    assert d.delete == {other.run_id}

"""The Recovery Readiness Score (acceptance criterion B6): a backup that was never
test-restored is never shown as recoverable."""

from datetime import UTC, datetime, timedelta

from backupvault.recovery.readiness import Evidence, evaluate

NOW = datetime(2026, 11, 30, 12, 0, tzinfo=UTC)


def evidence(**kw: object) -> Evidence:
    base = {
        "now": NOW, "interval_s": 86_400, "fresh_days": 30, "last_backup_at": NOW - timedelta(hours=3),
        "last_backup_verified": True, "live_copies": 2, "configured_destinations": 2, "key_exported": True,
        "key_verified": True, "server_online": True, "healthy_destinations": 2,
    }  # fmt: skip
    base.update(kw)
    return Evidence(**base)  # type: ignore[arg-type]


def test_no_backup_is_unprotected() -> None:
    r = evaluate(evidence(last_backup_at=None, live_copies=0))
    assert (r.score, r.level) == (0, "unprotected")


def test_everything_green_but_never_tested_is_unproven_and_capped() -> None:
    r = evaluate(evidence())
    assert r.level == "unproven" and r.never_tested
    assert r.score <= 69


def test_a_passing_test_raises_it_to_recoverable() -> None:
    before = evaluate(evidence())
    after = evaluate(
        evidence(
            last_test_at=NOW - timedelta(days=1),
            last_test_passed=True,
            last_pass_at=NOW - timedelta(days=1),
        )
    )
    assert after.level == "recoverable" and after.score > before.score and after.score >= 85


def test_a_failing_test_lowers_it_and_marks_it_at_risk() -> None:
    r = evaluate(
        evidence(last_test_at=NOW, last_test_passed=False, last_pass_at=NOW - timedelta(days=3))
    )
    assert r.level == "at_risk" and r.score <= 49


def test_an_old_passing_test_stops_counting() -> None:
    r = evaluate(
        evidence(
            last_test_at=NOW - timedelta(days=90),
            last_test_passed=True,
            last_pass_at=NOW - timedelta(days=90),
        )
    )
    assert r.level == "unproven"


def test_an_unproven_recovery_key_blocks_recoverable() -> None:
    r = evaluate(
        evidence(key_verified=False, last_test_at=NOW, last_test_passed=True, last_pass_at=NOW)
    )
    assert r.level != "recoverable"
    assert any(c.key == "key" and c.ok is False for c in r.components)


def test_an_old_backup_loses_points_and_a_missing_agent_loses_the_restore_path() -> None:
    fresh = evaluate(evidence())
    stale = evaluate(evidence(last_backup_at=NOW - timedelta(days=5)))
    assert stale.score < fresh.score
    offline = evaluate(evidence(server_online=False))
    assert next(c for c in offline.components if c.key == "path").points < 15


def test_every_copy_corrupt_is_at_risk() -> None:
    r = evaluate(evidence(live_copies=0, corrupt_copies=2, healthy_destinations=0))
    assert r.level == "at_risk" and r.score <= 25


def test_one_copy_scores_below_two() -> None:
    tested = {"last_test_at": NOW, "last_test_passed": True, "last_pass_at": NOW}
    one = evaluate(evidence(live_copies=1, healthy_destinations=1, **tested))
    two = evaluate(evidence(**tested))
    assert one.score < two.score
    # Untested, both are capped at the same ceiling: redundancy cannot buy "recoverable".
    assert evaluate(evidence(live_copies=1)).score <= 69


def test_components_add_up_to_the_score_before_caps() -> None:
    r = evaluate(evidence(last_test_at=NOW, last_test_passed=True, last_pass_at=NOW))
    assert r.score == sum(c.points for c in r.components) and r.score <= 100

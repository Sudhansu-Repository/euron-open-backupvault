"""Acceptance criterion B12: the API refuses to boot in production with unsafe settings."""

import pytest

from backupvault.core.config import Settings

SAFE = {
    "environment": "production", "session_secret": "s" * 48, "local_master_key": "m" * 48, "key_mode": "kms",
    "cookie_secure": True, "storage": "s3", "public_url": "https://backups.example.com",
    "agent_gateway_url": "https://gateway.example.com", "cors_origins": ["https://backups.example.com"], "metrics_token": "t" * 48,
}  # fmt: skip


def test_a_safe_production_configuration_boots() -> None:
    Settings(**SAFE).guard()  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("change", "fragment"),
    [
        ({"session_secret": "dev-session-secret-not-for-production"}, "SESSION_SECRET"),
        ({"key_mode": "local"}, "KEY_MODE must be kms"),
        ({"cookie_secure": False}, "COOKIE_SECURE"),
        ({"storage": "local"}, "STORAGE must be s3"),
        ({"cors_origins": ["*"]}, "CORS_ORIGINS"),
        ({"public_url": "http://backups.example.com"}, "PUBLIC_URL must be https"),
        ({"agent_gateway_url": "http://gateway:8081"}, "AGENT_GATEWAY_URL must be https"),
        ({"metrics_token": ""}, "METRICS_TOKEN"),
        ({"notify_allow_private": True}, "NOTIFY_ALLOW_PRIVATE"),
        ({"aws_endpoint_url": "http://floci:4566", "BACKUPVAULT_CLOUD": "aws"}, "AWS_ENDPOINT_URL"),
    ],
)
def test_each_unsafe_option_is_refused(change: dict[str, object], fragment: str) -> None:
    with pytest.raises(RuntimeError, match=fragment):
        Settings(**{**SAFE, **change}).guard()  # type: ignore[arg-type]


def test_all_problems_are_listed_at_once() -> None:
    s = Settings(environment="production")
    assert len(s.problems()) >= 6
    with pytest.raises(RuntimeError, match="unsafe production configuration"):
        s.guard()


def test_development_never_refuses() -> None:
    Settings(environment="development").guard()


def test_the_local_master_key_must_differ_from_the_session_secret() -> None:
    same = {**SAFE, "key_mode": "local", "local_master_key": "x" * 48, "session_secret": "x" * 48}
    assert any("must differ" in p for p in Settings(**same).problems())  # type: ignore[arg-type]

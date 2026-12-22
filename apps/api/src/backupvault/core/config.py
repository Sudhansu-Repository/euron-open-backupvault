"""Runtime configuration, validated once at boot.

Every setting comes from the environment and is read here only. The API, the agent
gateway, the worker and the CLI share one ``Settings``. Security relevant settings are
checked by ``guard()``, so a misconfigured production deployment refuses to start instead
of running with demo secrets, plain-HTTP agent traffic or keys that only exist on disk.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Annotated, Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

INSECURE_SECRETS = {"", "change-me", "replace-with-output-of-make-env", "dev", "secret"}

Environment = Literal["development", "test", "production"]


def _split(v: object) -> object:
    """Comma separated env strings become lists. pydantic-settings would try to JSON-decode
    a ``list[str]`` field first, so these fields are also annotated ``NoDecode``."""
    if isinstance(v, str):
        return [item.strip() for item in v.split(",") if item.strip()]
    return v


def _insecure(value: str) -> bool:
    return value in INSECURE_SECRETS or "not-for-production" in value or len(value) < 32


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=None, extra="ignore", case_sensitive=False)

    environment: Environment = "development"
    log_level: str = "INFO"
    cloud: Literal["local", "floci", "aws"] = Field("local", alias="BACKUPVAULT_CLOUD")

    # BackupVault's own database: organizations, servers, jobs, runs, artifacts, keys.
    database_url: str = "postgresql+asyncpg://backupvault:backupvault@localhost:6342/backupvault"
    db_pool_size: int = Field(10, ge=1, le=200)
    db_max_overflow: int = Field(20, ge=0, le=400)
    db_pool_timeout_s: float = Field(10.0, gt=0, le=120)
    # Required: job wake-ups, the agents' long-poll and rate limits. Durable state is always
    # in Postgres; Redis only carries signals.
    redis_url: str = "redis://localhost:6379/0"

    session_secret: str = "dev-session-secret-not-for-production"  # noqa: S105 refused in production by guard()
    session_ttl_hours: int = Field(12, ge=1, le=24 * 30)
    cookie_secure: bool = False
    cors_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:6310", "http://127.0.0.1:6310"]
    )
    public_url: str = "http://localhost:6310"

    # Secrets (database passwords, destination credentials, recovery keys, the agent signing
    # key) are sealed before storage: AES-256-GCM under a local key, or AWS KMS (Floci
    # locally) with the record bound into the encryption context.
    key_mode: Literal["local", "kms"] = "local"
    local_master_key: str = "dev-local-master-key-not-for-production"
    kms_key_id: str = "alias/backupvault-local"

    aws_region: str = "us-east-1"
    aws_endpoint_url: str | None = None
    s3_force_path_style: bool = False
    # Archived run logs. Rows keep only the object key.
    storage: Literal["local", "s3"] = "local"
    objects_bucket: str = "backupvault-local-objects"
    local_storage_dir: str = "./.data/objects"
    max_body_bytes: int = Field(1_000_000, ge=10_000)
    # Agents report the index of a file backup in their result, which can be large.
    gateway_max_body_bytes: int = Field(64_000_000, ge=1_000_000)

    # The agent gateway, as agents on servers reach it.
    agent_gateway_url: str = "http://localhost:6335"
    agent_poll_wait_s: int = Field(25, ge=1, le=60)
    agent_heartbeat_s: int = Field(15, ge=2, le=300)
    agent_offline_after_s: int = Field(60, ge=5, le=3600)
    agent_job_ttl_s: int = Field(300, ge=10, le=3600)
    agent_enrollment_ttl_s: int = Field(1800, ge=60, le=86_400)
    # Prebuilt agent binaries (backupvault-agent-linux-amd64, -arm64) shipped in the image.
    agent_binaries_dir: str = "./.data/agent-bin"

    # Runs.
    run_timeout_s: int = Field(4 * 3600, ge=30, le=7 * 86_400)
    run_retry_backoff_s: int = Field(60, ge=1, le=86_400)
    run_log_max_chars: int = Field(16_000, ge=1_000, le=200_000)
    # Verification and recovery tests.
    verify_timeout_s: int = Field(3600, ge=30, le=86_400)
    verify_interval_days: int = Field(7, ge=1, le=365)
    # The wait before the first retry of a missing copy; it doubles each time, up to an hour.
    repair_backoff_s: int = Field(60, ge=1, le=3600)
    recovery_timeout_s: int = Field(1800, ge=30, le=86_400)
    recovery_network: str = "backupvault_default"
    # A recovery test older than this no longer counts toward readiness.
    recovery_fresh_days: int = Field(30, ge=1, le=365)
    # A destination reporting less free space than this raises a capacity alert.
    capacity_warn_free_bytes: int = Field(1_000_000_000, ge=0)
    # Delete artifacts this long after they left retention (a grace period for mistakes).
    delete_grace_s: int = Field(0, ge=0, le=30 * 86_400)

    # Notifications. ``smtp`` delivers to a mail server (Mailpit locally), ``ses`` to Amazon
    # SES (Floci locally).
    email_backend: Literal["smtp", "ses"] = "smtp"
    email_from: str = "backupvault@example.com"
    smtp_host: str = "localhost"
    smtp_port: int = Field(1025, ge=1, le=65535)
    notify_timeout_s: float = Field(10.0, gt=0, le=60)
    # Webhook destinations may resolve to private addresses only when this is set (local demo).
    notify_allow_private: bool = False

    # Short response caches (docs/architecture/HLD.md, caching layers).
    dashboard_cache_ttl_s: int = Field(15, ge=0, le=3_600)

    # The worker (``backupvault worker``).
    worker_poll_interval_s: float = Field(2.0, gt=0, le=300)
    worker_metrics_port: int = Field(9464, ge=0, le=65535)
    worker_concurrency: int = Field(3, ge=1, le=64)

    # Abuse limits on credential routes.
    login_rpm_per_ip: int = Field(20, ge=1)
    enroll_rpm_per_ip: int = Field(30, ge=1)

    otel_enabled: bool = False
    # Bearer token required on /metrics of the API and the gateway when set. Required in
    # production: the gateway's hostname is public, and so is anything the load balancer routes.
    metrics_token: str = ""

    # The CLI. ``backupvault serve`` trusts X-Forwarded-For only from these addresses (the
    # load balancer's network); ``create-admin`` reads the password from
    # BACKUPVAULT_ADMIN_PASSWORD.
    port: int = Field(8080, ge=1, le=65535)
    forwarded_allow_ips: str = "127.0.0.1"
    admin_password: str = Field("", alias="BACKUPVAULT_ADMIN_PASSWORD")

    # ``backupvault seed``: the demo people's password and the demo's data sources.
    demo_password: str = Field("Demo-Owner-Pass-1", alias="BACKUPVAULT_DEMO_PASSWORD")
    demo_sftp_password: str = Field("", alias="BACKUPVAULT_SFTP_PASSWORD")
    demo_server_name: str = Field("app-1", alias="BACKUPVAULT_DEMO_SERVER")

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_lists(cls, v: object) -> object:
        return _split(v)

    def problems(self) -> list[str]:
        """Every unsafe production option, so an operator fixes them all in one restart."""
        problems: list[str] = []
        if _insecure(self.session_secret):
            problems.append("SESSION_SECRET must be a random value of at least 32 characters")
        if self.key_mode == "local" and _insecure(self.local_master_key):
            problems.append(
                "LOCAL_MASTER_KEY must be a random value of 32+ characters (or KEY_MODE=kms)"
            )
        if self.key_mode == "local" and self.local_master_key == self.session_secret:
            problems.append("LOCAL_MASTER_KEY and SESSION_SECRET must differ")
        if self.key_mode == "local":
            problems.append(
                "KEY_MODE must be kms in production: recovery keys sealed only under a key "
                "that lives on the same host are lost with it"
            )
        if self.cloud == "aws" and self.aws_endpoint_url:
            problems.append("AWS_ENDPOINT_URL must be unset when BACKUPVAULT_CLOUD=aws")
        if not self.cookie_secure:
            problems.append("COOKIE_SECURE must be true in production")
        if self.storage == "local":
            problems.append("STORAGE must be s3 in production (the API and the worker share logs)")
        if any(origin.strip() == "*" for origin in self.cors_origins):
            problems.append("CORS_ORIGINS must list origins, never *")
        if not self.public_url.startswith("https://"):
            problems.append("PUBLIC_URL must be https in production")
        if not self.agent_gateway_url.startswith("https://"):
            problems.append(
                "AGENT_GATEWAY_URL must be https in production (agents carry data keys)"
            )
        if self.notify_allow_private:
            problems.append("NOTIFY_ALLOW_PRIVATE must be false in production")
        if _insecure(self.metrics_token):
            problems.append("METRICS_TOKEN must be a random value of at least 32 characters")
        if not self.redis_url:
            problems.append("REDIS_URL is required")
        return problems

    def guard(self) -> None:
        """Refuse to boot in production with demo secrets or unsafe options."""
        if self.environment != "production":
            return
        if problems := self.problems():
            raise RuntimeError("unsafe production configuration: " + "; ".join(problems))


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    settings.guard()
    return settings

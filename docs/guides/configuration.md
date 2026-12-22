# Configuration reference

Read once at boot by `core/config.py`. Names are not case-sensitive. The API, gateway, worker and
CLI share them. Lists are comma separated.

## Core

| Variable | Default | Notes |
| --- | --- | --- |
| `ENVIRONMENT` | `development` | `development`, `test`, `production` |
| `LOG_LEVEL` | `INFO` | |
| `BACKUPVAULT_CLOUD` | `local` | `local`, `floci`, `aws` |
| `DATABASE_URL` | local PostgreSQL on 6342 | `postgresql+asyncpg://...` |
| `DB_POOL_SIZE`, `DB_MAX_OVERFLOW`, `DB_POOL_TIMEOUT_S` | 10, 20, 10 | per process |
| `REDIS_URL` | `redis://localhost:6379/0` | required |
| `PORT` | 8080 | used by `serve` |
| `FORWARDED_ALLOW_IPS` | `127.0.0.1` | proxies trusted for `X-Forwarded-For` |

## Web, sessions and limits

| Variable | Default | Notes |
| --- | --- | --- |
| `SESSION_SECRET` | dev value | 32+ random characters |
| `METRICS_TOKEN` | empty | bearer token `/metrics` demands on the API and the gateway; empty leaves it open (local only), required in production |
| `SESSION_TTL_HOURS` | 12 | |
| `COOKIE_SECURE` | `false` | `true` in production |
| `CORS_ORIGINS` | localhost:6310 | |
| `PUBLIC_URL` | `http://localhost:6310` | |
| `LOGIN_RPM_PER_IP`, `ENROLL_RPM_PER_IP` | 20, 30 | |
| `MAX_BODY_BYTES` | 1000000 | |
| `GATEWAY_MAX_BODY_BYTES` | 64000000 | |
| `DASHBOARD_CACHE_TTL_S` | 15 | 0 disables |
| `API_INTERNAL_URL` | `http://localhost:6330` | web app only; also resolved at build time |

## Sealing and storage

| Variable | Default | Notes |
| --- | --- | --- |
| `KEY_MODE` | `local` | `local` or `kms`; choose before first use |
| `LOCAL_MASTER_KEY` | dev value | `local` mode; 32+ characters, different from `SESSION_SECRET` |
| `KMS_KEY_ID` | `alias/backupvault-local` | |
| `AWS_REGION` | `us-east-1` | |
| `AWS_ENDPOINT_URL` | unset | emulator only; refused with `BACKUPVAULT_CLOUD=aws` in production |
| `S3_FORCE_PATH_STYLE` | `false` | |
| `STORAGE` | `local` | run-log archive: `local` or `s3` |
| `OBJECTS_BUCKET` | `backupvault-local-objects` | |
| `LOCAL_STORAGE_DIR` | `./.data/objects` | |

## Agents

| Variable | Default |
| --- | --- |
| `AGENT_GATEWAY_URL` | `http://localhost:6335` |
| `AGENT_POLL_WAIT_S` | 25 |
| `AGENT_HEARTBEAT_S` | 15 |
| `AGENT_OFFLINE_AFTER_S` | 60 |
| `AGENT_JOB_TTL_S` | 300 |
| `AGENT_ENROLLMENT_TTL_S` | 1800 |
| `AGENT_BINARIES_DIR` | `./.data/agent-bin` (`/app/agent-bin` in the image) |

## Runs, verification and worker

| Variable | Default | Notes |
| --- | --- | --- |
| `RUN_TIMEOUT_S` | 14400 | backup and restore |
| `RUN_RETRY_BACKOFF_S` | 60 | multiplied by the attempt |
| `RUN_LOG_MAX_CHARS` | 16000 | excerpt kept in the row |
| `VERIFY_TIMEOUT_S` | 3600 | |
| `VERIFY_INTERVAL_DAYS` | 7 | |
| `REPAIR_BACKOFF_S` | 60 | |
| `DELETE_GRACE_S` | 0 | |
| `RECOVERY_TIMEOUT_S` | 1800 | |
| `RECOVERY_FRESH_DAYS` | 30 | |
| `RECOVERY_NETWORK` | `backupvault_default` | only the demo seed reads it, to configure its containerised agent; agents installed with `install.sh` have none and test over a loopback port |
| `CAPACITY_WARN_FREE_BYTES` | 1000000000 | overview alert |
| `WORKER_POLL_INTERVAL_S` | 2.0 | |
| `WORKER_CONCURRENCY` | 3 | |
| `WORKER_METRICS_PORT` | 9464 | 0 disables |

## Notifications

| Variable | Default | Notes |
| --- | --- | --- |
| `EMAIL_BACKEND` | `smtp` | `smtp` (no TLS or login) or `ses` |
| `EMAIL_FROM` | `backupvault@example.com` | |
| `SMTP_HOST`, `SMTP_PORT` | localhost, 1025 | |
| `NOTIFY_TIMEOUT_S` | 10 | |
| `NOTIFY_ALLOW_PRIVATE` | `false` | also allows `http://` webhooks |

## Other

| Variable | Notes |
| --- | --- |
| `OTEL_ENABLED` | `false`; with `OTEL_EXPORTER_OTLP_ENDPOINT` |
| `BACKUPVAULT_ADMIN_PASSWORD` | read by `create-admin` |
| `BACKUPVAULT_DEMO_PASSWORD`, `BACKUPVAULT_SFTP_PASSWORD`, `BACKUPVAULT_DEMO_SERVER` | demo seed only |

## Production guard

With `ENVIRONMENT=production` all of these are required: a strong `SESSION_SECRET`,
`KEY_MODE=kms`, `STORAGE=s3`, `COOKIE_SECURE=true`, explicit CORS origins, HTTPS `PUBLIC_URL`
and `AGENT_GATEWAY_URL`, `NOTIFY_ALLOW_PRIVATE=false`, a strong `METRICS_TOKEN`, `REDIS_URL`, and no `AWS_ENDPOINT_URL`
when `BACKUPVAULT_CLOUD=aws`.

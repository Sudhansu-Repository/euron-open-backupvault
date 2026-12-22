# High-level design

<img src="../assets/diagrams/architecture.svg" alt="Architecture" width="100%">

## Components

| Component | Process | Responsibility |
| --- | --- | --- |
| Web app | Next.js, port 6310 locally | Dashboard; proxies `/api`, `/healthz`, `/readyz`, `/docs`, `/openapi.json` to the API |
| API | `backupvault serve` | Authentication, roles, configuration, restore planning, read models, encrypted download |
| Agent gateway | `backupvault gateway` | The only surface agents use (`/agent/v1/*`) |
| Worker | `backupvault worker` | Scheduling, runs, restores, recovery tests, verification, repair, deletions, notifications, housekeeping |
| Migrate | `backupvault migrate` | Applies Alembic migrations |
| Agent | `backupvault-agent run` | Runs on each protected server and does all data movement |
| PostgreSQL | | Every durable record, the work queue and the audit log |
| Redis | | Wake-up signals, rate limits, the overview cache |
| Object storage | S3 or disk | Archived run logs only. Backups go to your destinations |

## Request and data paths

1. A run is queued (schedule or "Back up now").
2. A worker claims it with `FOR UPDATE SKIP LOCKED`, creates a data key and queues a signed
   operation for the job's server.
3. The agent, long polling the gateway, receives it, dumps or archives the source, compresses,
   encrypts and streams to every destination at once.
4. The agent posts the result. The worker records artifacts, then retention, verification and
   notifications follow.

## Scaling and availability

API, gateway, worker and web hold no durable state. Work is claimed with row locks or guarded
updates, so several workers can run. Redis only carries signals: a lost wake-up costs at most one
poll interval (`WORKER_POLL_INTERVAL_S`, default 2 s). Each worker runs up to
`WORKER_CONCURRENCY` (3) items at once and each agent up to 4 operations. On SIGTERM a worker
stops claiming and waits up to 120 s for running work. `/healthz` is liveness; `/readyz` checks
PostgreSQL and Redis.

## Caching layers

| What | Where | Key | TTL | Invalidation |
| --- | --- | --- | --- | --- |
| Overview response | Redis | `bv:overview:<org id>` | `DASHBOARD_CACHE_TTL_S` (15 s), 0 disables | Expiry only, so the overview can lag by up to the TTL |
| Agent signing key | API, gateway and worker process memory | one per process | process life | restart |
| Sign-in and enrollment counters | Redis | `bv:rl:<name>:<minute>` | 120 s | expiry |
| Server state in the dashboard | TanStack Query | per query | per query class | refetch and mutations |

API responses carry `Cache-Control: no-store`. If Redis is unavailable the cache is treated as a
miss and rate limits let requests through; account lockout stays in PostgreSQL.

## Observability

JSON logs with request ids; `X-Request-Id` is accepted and returned. Metrics are on `/metrics`
of the API and gateway, and on `WORKER_METRICS_PORT` (9464) for the worker. Names start with
`backupvault_` (runs, run duration and bytes, verifications, restores, recovery tests,
retention deletions, notifications, agent requests and jobs, HTTP, dependency errors, worker
ticks). Set `OTEL_ENABLED=true` and the standard `OTEL_EXPORTER_OTLP_ENDPOINT` to export traces
from the API.

"""Prometheus metrics. Each one is incremented at a real call site (named next to it). The
API and the agent gateway serve them on ``/metrics``; the worker on
``WORKER_METRICS_PORT``."""

from __future__ import annotations

from prometheus_client import Counter, Histogram

_LATENCY = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30, 60, 120, 300)
_LONG = (1, 2.5, 5, 10, 20, 30, 60, 120, 300, 600, 1200, 1800)

# core/middleware.py
HTTP_REQUESTS = Counter(
    "backupvault_http_requests_total",
    "HTTP requests by route template",
    ["method", "route", "status"],
)
HTTP_SECONDS = Histogram(
    "backupvault_http_request_seconds",
    "HTTP request latency by route template",
    ["route"],
    buckets=_LATENCY,
)
# runs/service.py
RUNS = Counter("backupvault_runs_total", "Backup runs by kind and outcome", ["kind", "outcome"])
RUN_SECONDS = Histogram(
    "backupvault_run_seconds", "Duration of backup runs", ["kind"], buckets=_LONG
)
RUN_BYTES = Counter(
    "backupvault_run_stored_bytes_total", "Encrypted bytes written to destinations", ["kind"]
)
# runs/verify.py
VERIFICATIONS = Counter(
    "backupvault_verifications_total", "Artifact integrity verifications", ["outcome"]
)
# restores/service.py
RESTORES = Counter("backupvault_restores_total", "Restores by outcome", ["outcome"])
# recovery/service.py
RECOVERY_TESTS = Counter(
    "backupvault_recovery_tests_total", "Automated recovery tests by outcome", ["outcome"]
)
# retention in runs/retention.py
RETENTION_DELETES = Counter(
    "backupvault_retention_deleted_total", "Artifacts deleted by retention", ["outcome"]
)
# notifications/service.py
NOTIFICATIONS = Counter(
    "backupvault_notifications_total",
    "Notifications by channel kind and outcome",
    ["kind", "outcome"],
)
# gateway/router.py
AGENT_REQUESTS = Counter(
    "backupvault_agent_requests_total",
    "Agent gateway calls by endpoint and outcome",
    ["endpoint", "outcome"],
)
AGENT_JOBS = Counter(
    "backupvault_agent_jobs_total", "Operations sent to server agents", ["op", "outcome"]
)
AGENT_JOB_SECONDS = Histogram(
    "backupvault_agent_job_seconds",
    "Time from queueing an agent operation to its result",
    ["op"],
    buckets=_LATENCY,
)
# core/kv.py, dashboard/service.py
CACHE = Counter("backupvault_cache_requests_total", "Cache lookups", ["cache", "result"])
DEPENDENCY_ERRORS = Counter(
    "backupvault_dependency_errors_total",
    "Failed calls to a dependency",
    ["dependency", "operation"],
)
# audit/service.py
AUDIT_ENTRIES = Counter(
    "backupvault_audit_entries_total", "Audit entries written, by action group", ["group"]
)
# worker.py
WORKER_TICKS = Counter("backupvault_worker_ticks_total", "Worker loop iterations", ["outcome"])

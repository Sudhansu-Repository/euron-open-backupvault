# ADR 0004: PostgreSQL is the queue, a dedicated worker instead of Celery

Status: accepted.

**Decision.** Runs, restores and tests are rows claimed with `FOR UPDATE SKIP LOCKED`; Redis only
wakes waiters.

**Consequences.** One source of truth and safe multiple workers. Recovery of work orphaned by a
crashed worker is implemented for backup runs only.

# Retention, verification and repair

## Retention

A policy keeps the last N, the newest of each of the last N days, ISO weeks and months, and can
cap age with `max_age_days`. Buckets use UTC. Whatever it says, it never removes:

- a protected backup,
- the newest verified backup of the job,
- a backup that a kept incremental builds on,

and a job is never left empty. A job without a policy keeps everything. Retention runs after a
run and after a successful verification. Removed copies are marked `deleting` and deleted by an
agent after `DELETE_GRACE_S` (default 0).

Manual deletion by an operator is refused for a protected backup, the only verified backup, and a
base that a later incremental needs.

## Verification

An agent re-reads the copy, authenticates every chunk and compares the SHA-256 with the one
recorded at backup time. It happens after a run (`verify_after`), on request, and every
`VERIFY_INTERVAL_DAYS` (7) for verified copies. If the check cannot run (agent or destination
unreachable) it is retried later and the copy is left as it was. A failed check marks the copy
`corrupt` or `missing` and raises `integrity.failed`.

## Repair

A `failed`, `missing` or `corrupt` copy is re-created from a healthy one, preferring a verified
source, with a delay starting at `REPAIR_BACKOFF_S` (60 s), doubling to at most one hour, for up
to 12 attempts.

A local path that is not marked shared is reachable only from the job's server.

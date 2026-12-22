# Low-level design

## Code layout

`apps/api/src/backupvault/<domain>/` holds `router.py` (HTTP), `schemas.py` (contract),
`service.py` (rules) and `models.py`. Tenant queries go through `core/scope.py`. Domains:
`auth, orgs, audit, servers, agents, gateway, resources, destinations, keys, policies, jobs,
runs, restores, recovery, notifications, dashboard, system`.

`apps/agent/internal/`: `agent` (loop), `envelope` (signature checks), `gateway` (client), `ops`
(operations), `db`, `files`, `dest`, `vault` (format and keys), `docker`.

## State machines

| Record | States |
| --- | --- |
| Run | `queued`, `running`, `succeeded`, `partial`, `failed`, `cancelled` |
| Artifact | `available`, `verified`, `failed`, `missing`, `corrupt`, `deleting`, `deleted` |
| Restore | `planned`, `queued`, `running`, `succeeded`, `failed` |
| Recovery test | `queued`, `running`, `passed`, `failed`, `error` |
| Server | `pending`, `ready`, `offline` |

Only a `queued` run can be cancelled.

## Runs

- The object key is `<job id>/<YYYY>/<MM>/<run id>.bva`, so a retry overwrites its own object.
  Destinations write to a temporary name or multipart upload, so a reader never sees half a file.
- A run has one data key, kept (wrapped) across retries; each attempt uses a new nonce prefix.
- A failed attempt is requeued up to `retry_max` times with a delay of
  `RUN_RETRY_BACKOFF_S * attempt`.
- At least one successful copy makes the run `succeeded` or `partial`.
- Only one queued or running run per job. Scheduled runs carry an idempotency key per slot.
- A run `running` longer than `RUN_TIMEOUT_S` plus 300 s is requeued.

## Schedules

`manual`, `interval` (300 s or more) or `cron` (five fields, UTC). With a window, a time outside
it moves to the next window opening. A window may cross midnight.

## Incremental file backups

A file counts as unchanged when type, size, modification time, mode, owner and link target match
the previous index; its recorded hash is carried over. `full_every` limits the chain length. A
restore replays the chain oldest first and applies each link's deletions.

## Agent operations

`agent.info`, `dest.check`, `db.check`, `backup.database`, `backup.files`, `restore.database`,
`restore.files`, `recovery.test`, `artifact.verify`, `artifact.copy`, `artifact.delete`.
An operation is stored with readable `params` and sealed secrets, delivered once, and its sealed
part is erased when it completes or expires.

<img src="../assets/diagrams/restore-flow.svg" alt="Restore flow" width="100%">

## Database dump and restore

| Engine | Backup | Restore |
| --- | --- | --- |
| PostgreSQL | `pg_dump -Fc -Z 0` | `pg_restore --single-transaction --exit-on-error` (targets older than 17 replay a generated SQL script); `--clean --if-exists` on overwrite |
| MySQL, MariaDB | `mysqldump --single-transaction --routines --triggers --events` | piped into `mysql`; not one transaction |
| SQLite | `sqlite3 .backup` | written beside the target, `PRAGMA integrity_check`, renamed over it |

On overwrite, objects that exist only in the target are left in place (SQLite replaces the file).

**Selected tables (PostgreSQL only).** Each name must be `schema.table`. `pg_restore -t` takes no
schema and brings back neither indexes nor constraints, so the agent builds a `pg_restore -L` list
file from the dump's own table of contents: the table, its rows, column defaults, owned sequences,
primary key, unique and check constraints and indexes. Foreign keys are not restored (they point at
tables that were not selected). A missing schema is created on the target, and a table that is not
in the backup fails the restore before anything is written.

## API conventions

List of runs uses cursor pagination (`cursor`, `limit` up to 100). Request bodies are limited to
`MAX_BODY_BYTES` (1 MB), agent results to `GATEWAY_MAX_BODY_BYTES` (64 MB). An organization or
resource you cannot see answers 404.

# Operations runbook

## Health

`/healthz`, `/readyz` and `/metrics` on the API and gateway; `/metrics` on port 9464 for the
worker. **System** (instance administrators) shows worker heartbeats and counts.

## What to back up

BackupVault does not back up itself. Keep:

1. The control plane's PostgreSQL database (managed snapshots on RDS).
2. The sealing key: `LOCAL_MASTER_KEY`, or the KMS key (do not schedule its deletion).
3. Every recovery key, outside the control plane.
4. A copy of `backupvault-restore` (`make agent-build`).

## Upgrades

Back up the database, deploy the new images, run `backupvault migrate`, then roll the services.
Agents are not updated automatically. Re-running a new install command replaces the binary and
re-enrolls the server.

## Rotation

- Encryption keys: **Rotate**, then export and prove the new version. Keep old recovery keys.
- `SESSION_SECRET`: change and restart; everyone signs in again.
- Agent credential: create a new install command for the server.
- `LOCAL_MASTER_KEY`: cannot be rotated in 0.1.0.

## Scaling

Add worker replicas or raise `WORKER_CONCURRENCY` when runs queue. Keep
`(processes) x (DB_POOL_SIZE + DB_MAX_OVERFLOW)` under the database limit.

## Disaster recovery

**Control plane lost, database and sealing key available:** restore the database, start the
services with the same key and URLs.

**Only artifacts and recovery key left:**

1. Find the files in the destination: `<prefix>/<job id>/<year>/<month>/<run id>.bva`.
2. `backupvault-restore inspect <file>` shows job name, engine and database.
3. `export BACKUPVAULT_RECOVERY_KEY='BVRK1-...'`
4. `backupvault-restore verify <file>`
5. `backupvault-restore extract --out ./restored <file>`
6. Load it: `pg_restore --no-owner -d <db> restored/restore.dump`,
   `mysql <db> < restored/restore.sql`, or use `restored/restore.db` as the SQLite file.

For an incremental file chain, `inspect` shows each file's `base_artifact_id` (the run it builds
on). Extract the full backup first, then each later one in order, into the same directory. The
tool does not apply deletions, so files removed between backups reappear.

## Stuck work

A restore or recovery test left `running` by a crashed worker is not requeued. Start a new
restore. For a test, the stuck row blocks further tests of that job and must be set to `error` in
the `recovery_tests` table.

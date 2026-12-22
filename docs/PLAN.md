# Euron Open BackupVault: plan for 0.1.0

Project #23 in `PROJECTS.md`. Source blueprint: `euron-open-source/briefs/23-backupvault.md`.
Program rules (`euron-open-source/CLAUDE.md`) win over the blueprint where they differ: MIT
license, Python/FastAPI control plane, Next.js 15 web app, a dedicated worker instead of
Celery, `/metrics` instead of a bundled Grafana, Go only for the agent and the standalone
restore tool.

## Purpose

**Who uses it.** Developers, small teams, agencies and SaaS operators who run their own
databases and file trees and want automated, encrypted backups under their own control,
without a managed backup subscription.

**The problem it removes.** A green "backup succeeded" light says nothing about whether the
data can be recovered. Most losses are discovered at restore time: a key nobody kept, an
artifact that rotted, a dump that never restores, a retention rule that pruned the last good
copy.

**The outcome it guarantees.** *We do not just tell you your data is backed up. We prove you
can recover it.* BackupVault takes encrypted backups, verifies every artifact, and regularly
restores them into a throwaway target and checks the result. A **Recovery Readiness Score**
per protected resource is computed from evidence (recent verified backup, a recovery key that
was proven to open real artifacts, a working restore path, a recent successful recovery
test), and a backup that has never been test-restored is never shown as fully recoverable.

The name is the contract: a "Vault" must keep data confidential and intact (client-side
AES-256-GCM, keys never stored beside the data, tamper detection) and must give it back
(restore anywhere, restore with nothing but the artifact and the recovery key).

## Acceptance criteria (each is an automated test)

| # | Criterion | Test |
| --- | --- | --- |
| B1 | Back up PostgreSQL and MySQL, destroy the source data, restore into a **different instance**, and the restored rows equal the originals | integration `test_backup_restore_databases.py` (`test_postgresql_backup_restores_into_another_instance`, `test_mysql_backup_restores_into_another_instance`: real Postgres and MySQL containers, row-level comparison) |
| B2 | An encrypted artifact is unreadable without the key; a wrong key fails cleanly; a flipped byte is detected as tampering; the standalone `backupvault-restore` CLI restores from only the artifact plus the recovery key | Go unit tests (format, tamper, wrong key) and integration `test_artifact_is_unreadable_without_the_key_and_restores_with_it` |
| B3 | Key material is never stored beside the data: no recovery key or data key in any destination object, none in any database row in plaintext | integration `test_keys_are_never_stored_beside_the_data` scans the destination objects and a dump of every table |
| B4 | Retention never deletes the last verified backup of a job or a protected backup | unit tests of the evaluator (`tests/unit/runs/test_retention.py`) and integration `test_retention_protects_last_verified_and_protected` |
| B5 | A restore into a non-empty target is refused unless explicitly confirmed; a destructive restore needs the typed confirmation | integration `test_restore_refuses_non_empty_target` |
| B6 | A never-tested backup scores below fully recoverable; a passing recovery test raises the score; a failing one lowers it and alerts | integration `test_readiness_score_and_recovery_test` |
| B7 | Multi-destination replication survives one destination being down; the missing copy is repaired when it returns | integration `test_replication_survives_destination_down` |
| B8 | A failed job retries safely: no duplicate or partial artifacts | integration `test_retry_is_idempotent` |
| B9 | RBAC: viewers cannot restore or delete, operators cannot manage keys or destinations, every mutation is in the audit log | integration `test_roles_and_audit` |
| B10 | File backups: include/exclude, symlinks, permissions and mtimes preserved, incremental chain, file-level restore and a restore at an earlier timestamp | integration `test_file_backup_incremental_restore` |
| B11 | SQLite backups restore and pass `PRAGMA integrity_check` | integration `test_sqlite_backup_restores_and_passes_integrity_check` |
| B12 | Production boot guard refuses demo secrets, insecure cookies, local-only key storage, wildcard CORS and non-HTTPS URLs | unit `tests/unit/core/test_production_guard.py` |
| B13 | The demo (`make up && make demo`) shows a protected fleet end to end over the real stack | e2e `e2e/tests/09-demo.spec.ts` |
| B14 | `/metrics` on the API and gateway demands the bearer `METRICS_TOKEN`, which production requires | unit `tests/unit/core/test_metrics_auth.py` and `test_production_guard.py` |
| B15 | Selected-table restore takes `schema.table` and brings back rows, sequences, keys and indexes | integration `test_selected_tables_restore_with_their_indexes_and_constraints`, Go unit tests in `internal/db` |
| B16 | A restore or recovery test whose worker died is failed, not left running forever | integration `test_stale_running_restores_and_tests_are_failed` |
| B17 | A job with stored backups is not deleted silently; deleting it with its backups removes the stored objects | integration `test_a_job_with_stored_backups_is_not_deleted_silently` |

## Scope of 0.1.0

**In.**

- Auth, organizations, roles `viewer < operator < admin`, audit log, rate limits, production
  boot guard. Instance administrators act as admins everywhere.
- **Servers and the Go agent.** One static binary (linux amd64 and arm64), outbound-only
  long-poll, Ed25519-signed operations from a fixed allowlist, enrolled with a one-time token
  (`install.sh`). Agents perform all data movement; the control plane never touches backup
  data except to proxy a download.
- **Connectors.** PostgreSQL (`pg_dump -Fc`, restore with `pg_restore`, selected tables),
  MySQL and MariaDB (`mysqldump`, single transaction), SQLite (`.backup`), file and directory
  trees (tar with permissions, symlinks, mtimes, include and exclude globs, incremental
  chains, versions).
- **Destinations.** Local path, S3-compatible (Floci S3 and RustFS tested; R2 and B2 are the
  same adapter with an endpoint), SFTP. Several destinations per job; every artifact copy
  recorded and repaired when a destination was down.
- **Pipeline.** zstd, then client-side AES-256-GCM in 1 MiB authenticated chunks, then
  upload. Per-run data keys wrapped by a key-encryption key (the recovery key) that the
  control plane keeps sealed (KMS on Floci/AWS or a local master key). Key rotation keeps
  retired keys for restores. A recovery key can be exported, and its custody is proven by a
  recovery-key drill that unwraps a real artifact.
- **Scheduling and retention.** Intervals and cron, backup windows, bandwidth limit,
  priority, retries with backoff, retention by last N, daily, weekly, monthly and age, with
  protected backups and a hard guarantee for the last verified one.
- **Verification and recovery proof.** Checksums and a manifest, full re-read verification of
  every chunk tag, scheduled re-verification, automated recovery tests that restore into a
  throwaway container (databases) or directory (files) and check row counts, schema and file
  hashes, and the Recovery Readiness Score.
- **Restore Center.** Preview, typed confirmation for destructive restores, restore into a
  different instance or server, selected tables (PostgreSQL only, each written `schema.table`; rows, defaults,
  sequences, primary key, unique and check constraints and indexes come back, foreign keys do not),
  single files and directories (restored files keep their full source path under the target), restore
  "as of a time" (the newest backup that finished at or before it, nothing replayed on top), encrypted archive download, and the standalone
  `backupvault-restore` CLI.
- **Notifications.** Webhook, Slack, Discord and email (SES in production, Mailpit locally)
  for failures, capacity, integrity and recovery-test results.
- **Dashboard and 16 screens**, `/metrics`, `/healthz`, `/readyz`, Terraform (modules,
  `local-floci`, `aws-dev`, `aws-prod`), CI, docs.

**Roadmap (not built).** MongoDB and Redis connectors, point-in-time recovery from WAL and
binlogs (0.1.0 restores "from a selected backup timestamp" by choosing the newest backup at or
before it), content-defined deduplication, immutable storage beyond what the destination
already enforces, Google Cloud Storage and Azure Blob adapters, Kubernetes, SSO, MFA.

## Architecture

```
Next.js dashboard  ->  FastAPI API  ->  PostgreSQL (metadata)     Redis (wake-ups, rate limits)
                          |  worker: scheduler, retention, verification, recovery tests, alerts
                          v
                    agent gateway (outbound long-poll, signed operations)
                          ^
        Go agent on each server: dump, tar, zstd, AES-256-GCM, upload / download, restore
                          |
        databases and files on the server      destinations: local, S3, SFTP
```

The control plane stores metadata and sealed secrets. Plaintext data exists only on the
server being protected and, during a restore, on the restore target.

## Data model

`users`, `organizations`, `memberships`, `revoked_sessions`, `system_keys`, `audit_logs`,
`servers`, `server_agents`, `agent_jobs`, `db_connections`, `file_sources`, `destinations`,
`encryption_keys`, `retention_policies`, `backup_jobs`, `job_destinations`, `backup_runs`,
`backup_artifacts`, `restore_jobs`, `recovery_tests`, `notification_channels`,
`notification_events`. Tenant tables carry `org_id` and are reached only through scoped
repositories. Secrets (database passwords, destination credentials, recovery keys, data
keys) are stored sealed; the API never returns them.

## Ports (project 23, base 6300)

web 6310, api 6330, agent gateway 6335, postgres 6342, redis 6379, floci 6366, mailpit 6325,
tf-aws-on-floci 6396. Extra services, all inside 63xx: RustFS S3 6350, SFTP 6322, demo source
PostgreSQL 6344, restore target PostgreSQL 6345, demo source MySQL 6346, restore target MySQL
6347, MariaDB (test profile) 6348.

## Test plan

Static (ruff, mypy strict, eslint, tsc, golangci-lint), unit (pytest with fakes for logic,
Vitest, `go test`), integration against real Postgres, MySQL, MariaDB, SQLite, RustFS, SFTP,
Floci and a real agent, OpenAPI drift, Playwright on the Floci stack, test matrix (storage
local or S3 by key mode local or KMS), Terraform validate, tflint, checkov and a full
`aws-dev` plan, apply, re-plan and destroy on a throwaway Floci, sanitization, gitleaks,
dependency audits, Puppeteer QA, clean-clone CI.

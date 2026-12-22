# Changelog

All notable changes are recorded here, in the format of
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/). This project uses
[semantic versioning](https://semver.org/).

## [0.1.0] - 2026-12-21

First release.

### Added

- Organizations with viewer, operator and admin roles, audit log, sign-in rate limit and lockout,
  production boot guard.
- Go server agent: one-time enrollment, outbound long poll, Ed25519-signed operations from a
  fixed list; `install.sh` served by the agent gateway.
- Backups of PostgreSQL, MySQL, MariaDB, SQLite and file trees (full and incremental).
- Local path, S3-compatible and SFTP destinations, with repair of missing or damaged copies.
- zstd compression and client-side AES-256-GCM, per-run data keys, key rotation, recovery-key
  export and custody proof.
- Interval and cron schedules, backup windows, bandwidth limit, priority, retries.
- Retention by last N, daily, weekly, monthly and age, with protected backups.
- Verification, automated recovery tests and the Recovery Readiness Score.
- Restore planning and confirmation, restore to another instance or server, encrypted download
  and the standalone `backupvault-restore` tool.
- Webhook, Slack, Discord and email notifications; Prometheus metrics (bearer `METRICS_TOKEN`) and
  health probes.
- Selected-table restores for PostgreSQL (`schema.table`) with indexes and constraints.
- Lost restores and recovery tests are failed by a worker sweep instead of staying running.
- Recovery test databases reachable from a host install (loopback port) as well as by container
  name on a Docker network.
- Capacity warnings when a destination crosses the free space limit.
- Deleting a job refuses while backups are stored, unless they are deleted with it.
- Next.js dashboard, Docker Compose stack on Floci, Terraform for AWS.

### Known limitations

See [README](README.md#known-limitations).

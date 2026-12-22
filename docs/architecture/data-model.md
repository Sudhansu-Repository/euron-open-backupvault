# Data model

PostgreSQL, created by `apps/api/src/backupvault/migrations/versions/0001_initial_schema.py`.
Tenant tables carry `org_id`.

| Table | Holds | Sensitive columns |
| --- | --- | --- |
| `users` | people, instance role, lockout state | `password_hash` (Argon2) |
| `revoked_sessions` | signed-out token ids | |
| `organizations`, `memberships` | tenants and roles | |
| `audit_logs` | append-only trail (trigger refuses update and delete) | |
| `system_keys` | agent signing key | `private_sealed` |
| `worker_heartbeats` | live workers | |
| `servers`, `server_agents` | servers, agent identity | hashes of the enrollment token and agent secret |
| `agent_jobs` | operations sent to agents | `sealed_secrets`, erased after completion |
| `db_connections` | database sources | `password_sealed` |
| `file_sources` | paths and globs | |
| `destinations` | storage targets | `secrets_sealed` |
| `encryption_keys` | key versions | `kek_sealed` |
| `retention_policies` | policies | |
| `backup_jobs`, `job_destinations` | what to back up, where | |
| `backup_runs` | runs, table fingerprint, log excerpt | `wrapped_dek` |
| `run_manifests` | file index of each file backup | file paths in clear |
| `backup_artifacts` | one row per stored copy, checksum, state | |
| `restore_jobs` | plans and results | |
| `recovery_tests` | checks and outcomes | |
| `notification_channels`, `notification_events` | channels and deliveries | `target_sealed` |

Deleting a job deletes its runs, artifact rows, restores and tests from the database. It does
**not** guarantee the stored objects are removed: delete the backups first if you want the
storage freed. A server, key, connection, source or destination that jobs use cannot be removed.

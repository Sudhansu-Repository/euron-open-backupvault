# Recovery tests and the Readiness Score

<img src="../assets/diagrams/recovery-readiness.svg" alt="Score" width="100%">

## Recovery test

Run on demand (operator) or every `recovery_test_every_days`. It takes the newest stored backup
and runs on the job's own server.

| Job | Target | Checks |
| --- | --- | --- |
| PostgreSQL, MySQL, MariaDB | disposable container, image matched to the source version, 1 GiB memory limit, removed afterwards | restore succeeds, same tables, row counts (skipped if the source changed during the dump), your checks |
| SQLite | temporary file | the above plus `PRAGMA integrity_check` |
| Files | temporary directory | chain restore, then every indexed file compared by SHA-256, links and directories |

Recovery checks are up to 10 statements starting with `SELECT`, `SHOW`, `PRAGMA` or `WITH`, each
with the expected first value. Test status is `passed`, `failed` or `error` (could not run). Only
one test per job at a time. See the [agent limitation](agent.md#recovery-test-limitation).

## Score

| Component | Full | Partial |
| --- | --- | --- |
| Recent backup | 35: verified and no older than 1.5 intervals | 60% if unverified; falls to 0 at 4 intervals |
| Second copy | 10: two or more live copies | 5 for one |
| Recovery key | 20: custody proven | 8 if exported only |
| Restore path | 15: agent online and a destination holding a copy tested healthy | 7 for one of the two |
| Recovery test | 8 to 20: passed within the freshness window | 0 if older |

The interval is the job's interval, the gap between cron times, or 7 days for manual jobs. The
freshness window is twice `recovery_test_every_days`, or `RECOVERY_FRESH_DAYS` (30).

| Level | When |
| --- | --- |
| `unprotected` | no successful backup (score 0) |
| `at_risk` | every copy failed verification (max 25), the latest test failed or errored (max 49), or score under 50 |
| `unproven` | no current passing test (max 69) |
| `partial` | tested, but something is still missing |
| `recoverable` | score 85 or more, key proven, recent backup, passing test |

A destination counts as healthy only after you have run **Test** on it.

# Quickstart (local)

Requirements: Docker with Compose v2, `make`, `bash`, `openssl`.

```bash
make up
make demo
```

`make up` writes `deploy/compose/.env` with random local secrets (once), starts PostgreSQL,
Redis, Floci, Mailpit, the API, gateway, worker and web, applies the local Terraform, and starts
a demo "server" (`app-1`) with PostgreSQL and MySQL source and target databases and an SFTP
server. `make demo` seeds the organization Northwind Labs and takes a few minutes.

## Sign in

http://localhost:6310. The password for all three is printed by `make demo`.

| Role | Email |
| --- | --- |
| admin | `priya.raman@northwind.example` |
| operator | `daniel.okafor@northwind.example` |
| viewer | `lena.fischer@northwind.example` |

## Things to try

1. **Overview**: compare the readiness of the jobs. One database is never test-restored and one
   job fails on purpose (a wrong password).
2. **Backup jobs**: open a job, press **Back up now**, then **Test a restore**.
3. **Restore Center**: restore into "Restore target PostgreSQL" or "Restore target MySQL".
4. **Encryption**: export a recovery key and prove custody.
5. http://localhost:6325 shows the notification emails.

## Manage

```bash
make ps
make logs SERVICE=worker
make down          # also deletes all data
```

Ports can be changed in `deploy/compose/.env` (`BACKUPVAULT_WEB_PORT`, `BACKUPVAULT_API_PORT`,
`BACKUPVAULT_GATEWAY_PORT`, `BACKUPVAULT_PG_PORT`, `BACKUPVAULT_REDIS_PORT`,
`BACKUPVAULT_FLOCI_PORT`, `BACKUPVAULT_MAILPIT_PORT`, `BACKUPVAULT_SFTP_PORT`,
`BACKUPVAULT_PG_SOURCE_PORT`, `BACKUPVAULT_PG_TARGET_PORT`, `BACKUPVAULT_MYSQL_SOURCE_PORT`,
`BACKUPVAULT_MYSQL_TARGET_PORT`). All are bound to 127.0.0.1.

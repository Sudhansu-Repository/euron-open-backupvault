# Troubleshooting

| Symptom | Cause and fix |
| --- | --- |
| `run make env first` from Compose | `deploy/compose/.env` is missing: run `make env` or `make up` |
| Compose says `BACKUPVAULT_SFTP_PASSWORD` is missing | an old `.env`: delete it and run `make env`, after `make down` |
| Port already in use | override the port in `deploy/compose/.env` |
| `unsafe production configuration` | fix every item listed in the message |
| Server stays pending | the gateway URL must be reachable from the server; the link works once for 30 minutes. `journalctl -u backupvault-agent` |
| `the server is offline` | agent not running or no heartbeat for 60 s |
| `... is not installed on this server` | install the named client tool |
| `host key ... is not pinned` | press **Test** on the SFTP destination |
| `host key changed` | check the server; if expected, create the destination again |
| Database recovery test: `did not become ready` | see [where a recovery test database runs](../architecture/agent.md#where-a-recovery-test-database-runs); on a host install check that loopback ports can be published, and check the image can be pulled |
| Recovery test: `docker is not available` | the agent cannot reach the Docker socket |
| Download refused, `download_unavailable` | the destination is a path on the server; restore from it there, or mark it shared if the control plane mounts it |
| `target_not_empty` | tick overwrite and type the phrase, or choose an empty target |
| `wrong recovery key for this artifact` | the backup was made under another key version; check `key_id` with `inspect` |
| Sign-in: `account_locked` | wait 15 minutes, or run `create-admin` for an instance administrator |
| Webhook refused | must be HTTPS and public unless `NOTIFY_ALLOW_PRIVATE=true` |
| `make tf-aws-on-floci` fails on a busy port | set `TF_FLOCI_PORT` |

Logs: `make logs SERVICE=worker` (also `api`, `gateway`, `server-1`, `web`). Each run also has its
own log on its page.

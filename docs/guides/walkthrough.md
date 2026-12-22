# Walkthrough: protect a real server

This assumes a deployed control plane with HTTPS (see [deploy to AWS](deploy-aws.md)). The same
steps work in the local demo.

## 1. First account

```bash
BACKUPVAULT_ADMIN_PASSWORD='<strong password>' backupvault create-admin --email you@example.com --name "You"
```

Run it where the control plane's environment is available. It creates an instance administrator
and their organization. Add colleagues under **Team** with a temporary password.

## 2. Server

Install the database client tools on the server first ([list](../architecture/agent.md#what-the-agent-needs-on-the-host)).
Then **Servers**, **Add a server**, and run the command shown, as root. The server turns ready.

## 3. Destination

**Destinations**, **Add a destination**.

| Kind | Fields |
| --- | --- |
| Local | absolute path on the server; tick shared only if the control plane mounts the same path |
| S3 | bucket, region, optional endpoint (R2, B2, others) and prefix, access key and secret |
| SFTP | host, port, username, path, password or private key |

Press **Test**. It writes, reads and deletes a probe object, and pins the SFTP host key on first
use. SFTP backups are refused until the key is pinned.

## 4. Key

**Encryption**, **Create a key**, then export the recovery key, store it away from this server
(password manager and a printed copy), and **Prove** you hold it.

## 5. Sources

**Databases**: engine, host as seen from the server, port, database, user, password, or a file
path for SQLite. **File sources**: absolute paths, include and exclude globs relative to each
path (`logs`, `*.log`, `**/cache`).

## 6. Retention and job

Create a policy under **Retention**, then a job under **Backup jobs**: source, destinations, key,
policy, schedule, full or incremental (files), recovery test cadence and checks. Press
**Back up now** and read the run log.

## 7. Notifications

**Notifications**: webhook, Slack, Discord or email. Events: `backup.failed`, `backup.partial`,
`integrity.failed`, `recovery.failed`, `recovery.passed`, `capacity.warning`. Use the test
button.

## 8. Restore

1. Add a connection for the target database (files need only a server and a directory).
2. **Restore Center**: pick the job and a backup, or a time.
3. Review the preview. A target with data needs **Overwrite** and the typed phrase
   `restore <job name>`.

Files are restored under the target directory with their full source path: restoring
`/srv/app` into `/restore` produces `/restore/srv/app`. To restore only some files, give full
source paths such as `/srv/app/config`. For a restore onto another server, the copy must be in a
destination that server can reach (S3 or SFTP).

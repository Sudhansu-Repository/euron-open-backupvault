# Artifact format and keys

<img src="../assets/diagrams/backup-pipeline.svg" alt="Pipeline and keys" width="100%">

Implemented in `apps/agent/internal/vault`; key wrapping and recovery-key text are also
implemented in `apps/api/src/backupvault/keys/vaultfmt.py`, with a shared test vector.

## Layout

```
"BVAULT01" | uint32 header length | header JSON | chunk ... | trailer chunk
chunk = uint32 length | AES-256-GCM( flag byte | up to 1 MiB of payload )
```

- Payload: a zstd stream of the dump or tar.
- Nonce: 8 random bytes per artifact, then a 32-bit chunk counter.
- Additional data: SHA-256 of the header, then the chunk counter, so a changed header or a
  reordered chunk fails.
- Trailer (flag 1): chunk count, payload size, payload SHA-256 and source size. A missing trailer
  means truncation; data after it is rejected.

## Header (not encrypted)

Format version, cipher, chunk size, key id, wrapped data key, nonce prefix, compression, kind
(`pg_custom`, `mysql_sql`, `sqlite`, `tar`), creation time, and metadata: run id, job name and
id, job kind, engine, database name, and for incrementals the base run id. It contains no secret,
but it does reveal names.

## Keys

- **Recovery key (key-encryption key):** 32 random bytes per key version. Sealed at rest.
- **Data key:** 32 random bytes per run, stored wrapped (AES-256-GCM bound to the key id).
- **Text form:** `BVRK1-<first 8 of key id>-<groups of 6 base32 characters>`, ending in a CRC32
  checksum that catches typos.
- **Rotation:** creates a new version and moves jobs to it. Old versions stay so old backups can
  be opened. Export and prove the new one; old backups need the **old** recovery key.
- **Export:** admin only, audited, counted, and repeatable.
- **Custody proof:** you paste the key; it must match, and if a backup exists it must unwrap that
  backup's data key. Before any backup exists it is compared with the stored key only.

## Tool

```
backupvault-restore inspect <artifact>
backupvault-restore verify  [--key-file F] <artifact>
backupvault-restore extract [--key-file F] --out DIR <artifact>
```

Flags go before the artifact path; `-` reads stdin. The key comes from
`BACKUPVAULT_RECOVERY_KEY` or `--key-file`. `inspect` needs no key and does not authenticate.

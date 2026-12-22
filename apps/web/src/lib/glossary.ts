/** Plain-words explanations for BackupVault vocabulary, shown as inline hints. */
export const GLOSSARY = {
  readiness:
    "Not 'did the backup run' but 'can you get the data back'. The score comes from evidence: a recent verified backup, a second copy, a recovery key you proved you hold, a working restore path, and a recent test restore. A backup that was never test-restored never scores as recoverable.",
  recoveryTest:
    "A real restore of your newest backup into a throwaway database or folder, followed by checks (tables, row counts, file hashes). It proves the backup can be restored without touching your data.",
  recoveryKey:
    "The key that unlocks every backup made under a key version. Without it nobody can open the backups, including us. Export it, store it away from this server, then prove you hold it.",
  custody:
    "You paste the recovery key you wrote down and BackupVault checks that it opens the data key of a real backup. Only then does it count toward readiness.",
  agent:
    "A small program on your server. It connects out to BackupVault, runs a fixed list of signed operations, and encrypts every backup on the server before a byte leaves it.",
  verified:
    "BackupVault re-read the stored copy, authenticated every encrypted chunk and matched its checksum. A copy that was never verified might be damaged.",
  retention:
    "How many backups to keep. Whatever the policy says, BackupVault never deletes a protected backup, the newest verified backup, or one a kept incremental backup builds on.",
  incremental:
    "Only files that changed since the previous backup are stored. A restore replays the chain from the last full backup.",
  destination:
    "Where the encrypted copies are stored: a local or mounted path, an S3-compatible bucket, or an SFTP server. A job can write to several, so one outage does not lose the backup.",
  protected: "A protected backup is never deleted by a retention policy.",
  fingerprint:
    "The tables and row counts recorded when the backup was made. A recovery test compares the restored copy against them.",
} as const;

export type GlossaryKey = keyof typeof GLOSSARY;

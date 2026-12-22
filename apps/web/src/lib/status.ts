import type { ReadinessLevel, RestoreStatus, RunStatus, ServerStatus, TestStatus } from "./api/types";

/** The tone a state is drawn in. Always shown with an icon and a word, never by color alone. */
export type Tone = "success" | "warning" | "danger" | "info" | "primary" | "neutral";

export interface Look {
  label: string;
  tone: Tone;
}

export const RUN: Record<RunStatus, Look> = {
  queued: { label: "Queued", tone: "neutral" },
  running: { label: "Running", tone: "primary" },
  succeeded: { label: "Succeeded", tone: "success" },
  partial: { label: "Partial", tone: "warning" },
  failed: { label: "Failed", tone: "danger" },
  cancelled: { label: "Cancelled", tone: "neutral" },
};

export const ARTIFACT: Record<string, Look> = {
  available: { label: "Stored", tone: "info" },
  verified: { label: "Verified", tone: "success" },
  corrupt: { label: "Corrupt", tone: "danger" },
  missing: { label: "Missing", tone: "danger" },
  failed: { label: "Not written", tone: "danger" },
  deleting: { label: "Deleting", tone: "warning" },
  deleted: { label: "Deleted", tone: "neutral" },
};

export const SERVER: Record<ServerStatus, Look> = {
  pending: { label: "Waiting for the agent", tone: "neutral" },
  ready: { label: "Online", tone: "success" },
  offline: { label: "Offline", tone: "warning" },
};

export const CHECK: Record<string, Look> = {
  unknown: { label: "Not tested", tone: "neutral" },
  ok: { label: "Healthy", tone: "success" },
  error: { label: "Problem", tone: "danger" },
};

export const RESTORE: Record<RestoreStatus, Look> = {
  planned: { label: "Planned", tone: "neutral" },
  queued: { label: "Queued", tone: "neutral" },
  running: { label: "Restoring", tone: "primary" },
  succeeded: { label: "Restored", tone: "success" },
  failed: { label: "Failed", tone: "danger" },
  cancelled: { label: "Cancelled", tone: "neutral" },
};

export const TEST: Record<TestStatus, Look> = {
  queued: { label: "Queued", tone: "neutral" },
  running: { label: "Testing", tone: "primary" },
  passed: { label: "Passed", tone: "success" },
  failed: { label: "Failed", tone: "danger" },
  error: { label: "Could not run", tone: "warning" },
};

/** What a person should read from a readiness level. */
export const LEVEL: Record<ReadinessLevel, Look & { short: string }> = {
  recoverable: { label: "Proven recoverable", short: "Recoverable", tone: "success" },
  partial: { label: "Restores, with gaps", short: "Partial", tone: "info" },
  unproven: { label: "Backed up, never proven to restore", short: "Unproven", tone: "warning" },
  at_risk: { label: "At risk", short: "At risk", tone: "danger" },
  unprotected: { label: "No backup yet", short: "Unprotected", tone: "neutral" },
};

export function look<K extends string>(map: Record<K, Look>, key: string): Look {
  return (map as Record<string, Look>)[key] ?? { label: key, tone: "neutral" };
}

/** States that change by themselves: the UI keeps refreshing while a row is in one. */
export function inMotion(status: string): boolean {
  return status === "queued" || status === "running";
}

export const KIND_LABEL: Record<string, string> = {
  database: "Database",
  files: "Files",
  local: "Local path",
  s3: "S3 bucket",
  sftp: "SFTP",
  postgresql: "PostgreSQL",
  mysql: "MySQL",
  mariadb: "MariaDB",
  sqlite: "SQLite",
};

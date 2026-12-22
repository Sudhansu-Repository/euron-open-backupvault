/**
 * Query keys in one place, so invalidation after a mutation names exactly what it
 * touched. Everything inside an organization starts with ["o", orgId], so switching or
 * leaving an organization drops all of it at once.
 */
export const qk = {
  me: ["auth", "me"] as const,
  meta: ["meta"] as const,
  orgs: ["orgs"] as const,

  org: (oid: string) => ["o", oid] as const,
  members: (oid: string) => ["o", oid, "members"] as const,
  overview: (oid: string) => ["o", oid, "overview"] as const,
  servers: (oid: string) => ["o", oid, "servers"] as const,
  connections: (oid: string) => ["o", oid, "connections"] as const,
  sources: (oid: string) => ["o", oid, "sources"] as const,
  destinations: (oid: string) => ["o", oid, "destinations"] as const,
  keys: (oid: string) => ["o", oid, "keys"] as const,
  policies: (oid: string) => ["o", oid, "policies"] as const,
  jobs: (oid: string) => ["o", oid, "jobs"] as const,
  job: (oid: string, id: string) => ["o", oid, "job", id] as const,
  runs: (oid: string, filters: object = {}) => ["o", oid, "runs", filters] as const,
  run: (oid: string, id: string) => ["o", oid, "run", id] as const,
  runEntries: (oid: string, id: string, q: string) => ["o", oid, "run", id, "entries", q] as const,
  restores: (oid: string) => ["o", oid, "restores"] as const,
  restore: (oid: string, id: string) => ["o", oid, "restore", id] as const,
  tests: (oid: string, jobId?: string) => ["o", oid, "recovery-tests", jobId ?? null] as const,
  channels: (oid: string) => ["o", oid, "channels"] as const,
  notificationHistory: (oid: string) => ["o", oid, "notification-history"] as const,
  audit: (oid: string, filters: object = {}) => ["o", oid, "audit", filters] as const,
  system: ["system"] as const,
};

/** How long data stays fresh before a background refetch, by kind. */
export const STALE = {
  /** Something in motion (a backup running, a server being set up). */
  live: 2_000,
  /** Lists that change when someone acts: refetched on focus and after mutations. */
  list: 10_000,
  /** One record being looked at. */
  detail: 10_000,
  /** Settings and catalogs that rarely change. */
  config: 60_000,
  static: 300_000,
} as const;

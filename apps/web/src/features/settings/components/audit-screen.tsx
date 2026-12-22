"use client";

import { ScrollTextIcon } from "lucide-react";
import * as React from "react";

import { EmptyState } from "@/components/empty-state";
import { ErrorState } from "@/components/error-state";
import { PageHeader } from "@/components/page-header";
import { RoleNote } from "@/components/role-note";
import { Surface, SurfaceHeader } from "@/components/surface";
import { SimpleSelect } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { useCurrentOrg } from "@/features/orgs/api";
import { formatDateTime } from "@/lib/format";
import { can } from "@/lib/roles";

import { useAudit } from "../api";

export function AuditScreen() {
  const { role } = useCurrentOrg();
  const admin = can(role, "admin");
  return (
    <>
      <PageHeader title="Audit log" description="Every change, restore, key export and sign-in, with who and when. Append-only." />
      {admin ? <AuditPanel /> : <RoleNote>The audit log is for admins.</RoleNote>}
    </>
  );
}

const ACTION_FILTERS = [
  { value: "", label: "Everything" },
  { value: "run.", label: "Backup runs" },
  { value: "job.", label: "Backup jobs" },
  { value: "restore.", label: "Restores" },
  { value: "recovery_test.", label: "Recovery tests" },
  { value: "key.", label: "Encryption keys" },
  { value: "artifact.", label: "Stored copies" },
  { value: "destination.", label: "Destinations" },
  { value: "server.", label: "Servers" },
  { value: "connection.", label: "Databases" },
  { value: "org.", label: "Team" },
  { value: "auth.", label: "Sign-ins" },
];

function AuditPanel() {
  const [action, setAction] = React.useState("");
  const q = useAudit(action, true);
  return (
    <Surface>
      <SurfaceHeader
        title="Audit log"
        description="Append-only: the database itself refuses to change or delete an entry."
        action={<SimpleSelect value={action} onValueChange={setAction} aria-label="Filter" size="sm" className="w-52" options={ACTION_FILTERS} />}
      />
      <div className="divide-y divide-hairline px-5 pb-3">
        {q.isError ? (
          <ErrorState error={q.error} compact />
        ) : !q.data ? (
          <Skeleton className="mb-3 h-40" />
        ) : q.data.length === 0 ? (
          <EmptyState compact icon={ScrollTextIcon} title="No entries" description="Changes, backups and restores are recorded here as they happen." />
        ) : (
          q.data.map((e) => (
            <div key={e.id} className="grid gap-1 py-2.5 text-[13px] sm:grid-cols-[9rem_14rem_1fr]" data-qa="audit-row">
              <span className="tabular text-[12px] text-muted-foreground">{formatDateTime(e.at)}</span>
              <span className="font-mono text-[12px] font-medium">{e.action}</span>
              <span className="min-w-0 truncate text-muted-foreground">
                {e.actor_email ?? e.actor_role}
                {Object.keys(e.details).length > 0 && <span className="text-faint"> {summarize(e.details)}</span>}
              </span>
            </div>
          ))
        )}
      </div>
    </Surface>
  );
}

function summarize(details: Record<string, unknown>): string {
  return Object.entries(details)
    .filter(([, v]) => v != null && typeof v !== "object")
    .slice(0, 4)
    .map(([k, v]) => `${k}=${String(v).slice(0, 40)}`)
    .join(" ");
}


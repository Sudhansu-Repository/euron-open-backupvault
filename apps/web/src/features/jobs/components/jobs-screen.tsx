"use client";

import { PlayIcon, PlusIcon, ShieldCheckIcon } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import * as React from "react";
import { toast } from "sonner";

import { EmptyState } from "@/components/empty-state";
import { ErrorState } from "@/components/error-state";
import { Hint } from "@/components/hint";
import { PageHeader } from "@/components/page-header";
import { RoleNote } from "@/components/role-note";
import { ScoreRing } from "@/components/score-ring";
import { LevelChip, RunStatusChip } from "@/components/status-chips";
import { Surface } from "@/components/surface";
import { TableSkeleton } from "@/components/table-skeleton";
import { Button } from "@/components/ui/button";
import { Chip } from "@/components/ui/chip";
import { Switch } from "@/components/ui/switch";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useCurrentOrg } from "@/features/orgs/api";
import { errorMessage } from "@/lib/api/errors";
import { formatRelative } from "@/lib/format";
import { can } from "@/lib/roles";
import { describeSchedule } from "@/lib/schedule";
import { KIND_LABEL } from "@/lib/status";

import { useJobActions, useJobs } from "../api";
import { JobDialog } from "./job-dialog";

export function JobsScreen() {
  const { role } = useCurrentOrg();
  const operator = can(role, "operator");
  const q = useJobs();
  const actions = useJobActions();
  const router = useRouter();
  const [adding, setAdding] = React.useState(false);
  return (
    <>
      <PageHeader
        title="Backup jobs"
        description="Each job protects one database or folder, writes encrypted copies to your destinations on a schedule, and shows how provably recoverable it is."
        actions={operator && <Button size="sm" onClick={() => setAdding(true)} data-qa="add-job"><PlusIcon />Create a job</Button>}
      />
      {!operator && <RoleNote className="mb-4">Operators and admins create and run backup jobs.</RoleNote>}
      <Surface>
        {q.isError ? (
          <ErrorState error={q.error} onRetry={() => void q.refetch()} />
        ) : !q.data ? (
          <TableSkeleton rows={4} cols={6} />
        ) : q.data.length === 0 ? (
          <EmptyState icon={ShieldCheckIcon} title="Nothing is protected yet" description="Before the first job you need a server with an agent, a database or folder, a destination and an encryption key. Then a job ties them together." action={operator ? <Button size="sm" onClick={() => setAdding(true)}>Create a job</Button> : undefined} />
        ) : (
          <Table>
            <TableHeader>
              <TableRow><TableHead>Job</TableHead><TableHead>Copies at</TableHead><TableHead>Schedule</TableHead><TableHead>Last run</TableHead><TableHead>Readiness <Hint term="readiness" /></TableHead><TableHead className="w-32" /></TableRow>
            </TableHeader>
            <TableBody>
              {q.data.map((j) => (
                <TableRow key={j.id} data-qa="job-row" data-job={j.name}>
                  <TableCell>
                    <Link href={`/jobs/${j.id}`} className="font-medium hover:underline">{j.name}</Link>
                    <div className="text-[12px] text-muted-foreground">{KIND_LABEL[j.kind]}: {j.resource_name} on {j.server_name}</div>
                  </TableCell>
                  <TableCell><div className="flex flex-wrap gap-1">{j.destinations.map((d) => <Chip key={d.id} tone={d.status === "error" ? "danger" : "neutral"}>{d.name}</Chip>)}</div></TableCell>
                  <TableCell className="text-[12.5px]">{describeSchedule(j.schedule)}<div className="text-muted-foreground">{j.enabled ? (j.next_run_at ? `next ${formatRelative(j.next_run_at)}` : "") : "paused"}</div></TableCell>
                  <TableCell>{j.active_run_id ? <RunStatusChip status="running" /> : j.last_status ? <RunStatusChip status={j.last_status} /> : <span className="text-[12.5px] text-muted-foreground">never</span>}<div className="mt-1 text-[12px] text-muted-foreground">{formatRelative(j.last_run_at)}</div></TableCell>
                  <TableCell><div className="flex items-center gap-2.5"><ScoreRing score={j.readiness.score} level={j.readiness.level} size={40} /><LevelChip level={j.readiness.level} short /></div></TableCell>
                  <TableCell>
                    <div className="flex items-center justify-end gap-2">
                      {operator && <Switch checked={j.enabled} aria-label={`Schedule ${j.name}`} onCheckedChange={(v) => actions.setEnabled.mutate({ id: j.id, enabled: v })} />}
                      {operator && <Button variant="outline" size="xs" disabled={!!j.active_run_id || actions.runNow.isPending} onClick={() => actions.runNow.mutate(j.id, { onSuccess: () => toast.success("Backup started"), onError: (e) => toast.error(errorMessage(e)) })} data-qa="run-now"><PlayIcon />Run</Button>}
                    </div>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </Surface>
      <JobDialog open={adding} onOpenChange={setAdding} onCreated={(id) => router.push(`/jobs/${id}`)} />
    </>
  );
}

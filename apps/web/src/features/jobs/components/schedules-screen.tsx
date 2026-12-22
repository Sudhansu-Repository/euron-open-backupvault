"use client";

import { CalendarClockIcon, PencilIcon } from "lucide-react";
import * as React from "react";
import { toast } from "sonner";

import { EmptyState } from "@/components/empty-state";
import { ErrorState } from "@/components/error-state";
import { PageHeader } from "@/components/page-header";
import { RoleNote } from "@/components/role-note";
import { Surface } from "@/components/surface";
import { TableSkeleton } from "@/components/table-skeleton";
import { Button } from "@/components/ui/button";
import { Dialog, DialogBody, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Switch } from "@/components/ui/switch";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useCurrentOrg } from "@/features/orgs/api";
import { errorMessage } from "@/lib/api/errors";
import type { JobOut } from "@/lib/api/types";
import { formatDateTime, formatRelative } from "@/lib/format";
import { can } from "@/lib/roles";
import { describeSchedule, formToSchedule, scheduleToForm, type ScheduleForm } from "@/lib/schedule";

import { useJobActions, useJobs } from "../api";
import { ScheduleFields } from "./schedule-fields";

export function SchedulesScreen() {
  const { role } = useCurrentOrg();
  const operator = can(role, "operator");
  const q = useJobs();
  const actions = useJobActions();
  const [editing, setEditing] = React.useState<JobOut | null>(null);
  const upcoming = [...(q.data ?? [])].filter((j) => j.enabled && j.next_run_at).sort((a, b) => String(a.next_run_at).localeCompare(String(b.next_run_at)));
  return (
    <>
      <PageHeader title="Schedules" description="When each job runs next. Every slot runs once, even with several workers, and a failed run is retried with backoff on the same run." />
      {!operator && <RoleNote className="mb-4">Operators and admins change schedules.</RoleNote>}
      <Surface>
        {q.isError ? (
          <ErrorState error={q.error} onRetry={() => void q.refetch()} />
        ) : !q.data ? (
          <TableSkeleton rows={4} cols={5} />
        ) : q.data.length === 0 ? (
          <EmptyState icon={CalendarClockIcon} title="No schedules yet" description="Schedules belong to backup jobs. Create a job and choose how often it runs." />
        ) : (
          <Table>
            <TableHeader><TableRow><TableHead>Job</TableHead><TableHead>Schedule</TableHead><TableHead>Next run</TableHead><TableHead>Last run</TableHead><TableHead className="w-24">Active</TableHead><TableHead className="w-12" /></TableRow></TableHeader>
            <TableBody>
              {[...upcoming, ...q.data.filter((j) => !upcoming.includes(j))].map((j) => (
                <TableRow key={j.id} data-qa="schedule-row">
                  <TableCell className="font-medium">{j.name}<div className="text-[12px] font-normal text-muted-foreground">retries up to {j.retry_max}x · priority {j.priority}{j.bandwidth_kbps ? ` · ${j.bandwidth_kbps} KB/s cap` : ""}</div></TableCell>
                  <TableCell className="text-[12.5px]">{describeSchedule(j.schedule)}</TableCell>
                  <TableCell className="text-[12.5px]">{j.enabled && j.next_run_at ? <>{formatDateTime(j.next_run_at)}<div className="text-muted-foreground">{formatRelative(j.next_run_at)}</div></> : <span className="text-muted-foreground">{j.enabled ? "manual" : "paused"}</span>}</TableCell>
                  <TableCell className="text-[12.5px]">{formatRelative(j.last_run_at)}</TableCell>
                  <TableCell>{operator ? <Switch checked={j.enabled} aria-label={`Schedule ${j.name}`} onCheckedChange={(v) => actions.setEnabled.mutate({ id: j.id, enabled: v })} /> : j.enabled ? "On" : "Off"}</TableCell>
                  <TableCell>{operator && <Button variant="subtle" size="icon-sm" aria-label={`Edit the schedule of ${j.name}`} onClick={() => setEditing(j)}><PencilIcon /></Button>}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </Surface>
      <EditSchedule job={editing} onClose={() => setEditing(null)} />
    </>
  );
}

function EditSchedule({ job, onClose }: { job: JobOut | null; onClose: () => void }) {
  const actions = useJobActions();
  const [form, setForm] = React.useState<ScheduleForm | null>(null);
  const [error, setError] = React.useState("");
  React.useEffect(() => { setForm(job ? scheduleToForm(job.schedule) : null); setError(""); }, [job]);
  return (
    <Dialog open={!!job} onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="max-w-md">
        {form && (
          <form onSubmit={async (e) => { e.preventDefault(); if (!job) return; try { await actions.setSchedule.mutateAsync({ id: job.id, schedule: formToSchedule(form) }); toast.success("Schedule saved"); onClose(); } catch (err) { setError(errorMessage(err)); } }}>
            <DialogHeader><DialogTitle>Schedule for {job?.name}</DialogTitle><DialogDescription>Times are UTC.</DialogDescription></DialogHeader>
            <DialogBody className="space-y-3"><ScheduleFields value={form} onChange={setForm} />{error && <p role="alert" className="text-[12.5px] font-medium text-danger">{error}</p>}</DialogBody>
            <DialogFooter><Button type="button" variant="ghost" onClick={onClose}>Cancel</Button><Button type="submit" disabled={actions.setSchedule.isPending}>Save schedule</Button></DialogFooter>
          </form>
        )}
      </DialogContent>
    </Dialog>
  );
}

"use client";

import { AlertTriangleIcon, ArchiveRestoreIcon, CheckCircle2Icon } from "lucide-react";
import { useSearchParams } from "next/navigation";
import * as React from "react";
import { toast } from "sonner";

import { EmptyState } from "@/components/empty-state";
import { PageHeader } from "@/components/page-header";
import { RoleNote } from "@/components/role-note";
import { Segmented } from "@/components/segmented";
import { RestoreStatusChip } from "@/components/status-chips";
import { Surface, SurfaceHeader } from "@/components/surface";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Field } from "@/components/ui/label";
import { SimpleSelect } from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useJobs } from "@/features/jobs/api";
import { useCurrentOrg } from "@/features/orgs/api";
import { useConnections } from "@/features/resources/api";
import { useRuns } from "@/features/runs/api";
import { useServers } from "@/features/servers/api";
import { errorMessage } from "@/lib/api/errors";
import type { RestoreOut } from "@/lib/api/types";
import { formatBytes, formatDateTime, formatDuration } from "@/lib/format";
import { can } from "@/lib/roles";

import { useRestoreActions, useRestores } from "../api";

type Plan = { id: string; hash: string; plan: Record<string, unknown> };

export function RestoreScreen() {
  const { role } = useCurrentOrg();
  const operator = can(role, "operator");
  const params = useSearchParams();
  const jobs = useJobs();
  const conns = useConnections();
  const servers = useServers();
  const actions = useRestoreActions();
  const history = useRestores();

  const [jobId, setJobId] = React.useState(params.get("job") ?? "");
  const [when, setWhen] = React.useState<"latest" | "run" | "time">(params.get("run") ? "run" : "latest");
  const [runId, setRunId] = React.useState(params.get("run") ?? "");
  const [at, setAt] = React.useState("");
  const [connId, setConnId] = React.useState("");
  const [serverId, setServerId] = React.useState("");
  const [dir, setDir] = React.useState("/restore");
  const [tables, setTables] = React.useState("");
  const [paths, setPaths] = React.useState("");
  const [plan, setPlan] = React.useState<Plan | null>(null);
  const [overwrite, setOverwrite] = React.useState(false);
  const [typed, setTyped] = React.useState("");
  const [error, setError] = React.useState("");

  const job = jobs.data?.find((j) => j.id === (jobId || jobs.data?.[0]?.id));
  const runs = useRuns({ job_id: job?.id ?? "", status: "" }, 20);
  const restorable = (runs.data?.pages.flatMap((p) => p.items) ?? []).filter((r) => r.restorable);
  const compatible = (conns.data ?? []).filter((c) => {
    const fam = (e: string) => (e === "mariadb" ? "mysql" : e);
    const src = (conns.data ?? []).find((x) => x.id === job?.resource_id);
    return !src || fam(c.engine) === fam(src.engine);
  });
  // Never default to restoring over the database the backup came from.
  const defaultConn = compatible.find((c) => c.id !== job?.resource_id) ?? compatible[0];
  const isDb = job?.kind === "database";
  const livePlan = plan?.plan as Record<string, any> | undefined; // eslint-disable-line @typescript-eslint/no-explicit-any
  const destructive = !!livePlan && livePlan.target_empty === false;

  async function preview() {
    if (!job) return;
    setError(""); setPlan(null); setOverwrite(false); setTyped("");
    try {
      const out = await actions.plan.mutateAsync({
        run_id: when === "run" ? runId || restorable[0]?.id || null : null,
        job_id: when === "run" ? null : job.id,
        at: when === "run" ? null : when === "time" && at ? new Date(at).toISOString() : new Date().toISOString(),
        target: isDb ? { connection_id: connId || defaultConn?.id } : { server_id: serverId || servers.data?.[0]?.id, path: dir },
        tables: isDb ? tables.split(/[\s,]+/).filter(Boolean) : [],
        paths: isDb ? [] : paths.split("\n").map((p) => p.trim()).filter(Boolean),
      });
      setPlan({ id: out.id, hash: out.plan_hash, plan: out.plan });
    } catch (e) {
      setError(errorMessage(e));
    }
  }

  async function run() {
    if (!plan) return;
    setError("");
    try {
      await actions.execute.mutateAsync({ id: plan.id, plan_hash: plan.hash, overwrite, confirm_text: typed });
      toast.success("Restore started");
      setPlan(null);
    } catch (e) {
      setError(errorMessage(e));
    }
  }

  return (
    <>
      <PageHeader title="Restore Center" description="Preview first: nothing changes until you confirm. Restore to the same place, a different database instance, or a different server." />
      {!operator && <RoleNote className="mb-4">Viewers can see restores. Operators and admins run them.</RoleNote>}
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-[1.1fr_1fr]">
        <Surface>
          <SurfaceHeader title="1. Choose what to restore" />
          <div className="space-y-4 px-5 pb-5">
            {!jobs.data ? null : jobs.data.length === 0 ? (
              <EmptyState compact icon={ArchiveRestoreIcon} title="Nothing to restore yet" description="Restores start from a backup job's stored copies." />
            ) : (
              <>
                <Field label="Backup job" htmlFor="r-job"><SimpleSelect id="r-job" value={job?.id ?? ""} onValueChange={(v) => { setJobId(v); setPlan(null); setRunId(""); }} options={jobs.data.map((j) => ({ value: j.id, label: `${j.name} (${j.kind})` }))} /></Field>
                <Field label="From which backup"><Segmented ariaLabel="From which backup" value={when} onChange={(v) => { setWhen(v); setPlan(null); }} options={[{ value: "latest", label: "The newest" }, { value: "time", label: "As of a time" }, { value: "run", label: "A specific one" }]} /></Field>
                {when === "time" && <Field label="Restore the newest backup at or before" htmlFor="r-at" hint="The newest backup that finished at or before this time. Nothing is replayed on top of it, so later changes are not included."><Input id="r-at" type="datetime-local" value={at} onChange={(e) => setAt(e.target.value)} /></Field>}
                {when === "run" && <Field label="Backup" htmlFor="r-run"><SimpleSelect id="r-run" value={runId || restorable[0]?.id || ""} onValueChange={setRunId} options={restorable.map((r) => ({ value: r.id, label: `${formatDateTime(r.finished_at)} (${formatBytes(r.stored_bytes)}, ${r.artifacts.length} copies)` }))} placeholder="No restorable backup" /></Field>}
                <h3 className="pt-1 text-[13px] font-semibold">2. Choose where to restore it</h3>
                {isDb ? (
                  <>
                    <Field label="Target database" htmlFor="r-conn" hint="Pick a different instance to prove the backup restores somewhere else."><SimpleSelect id="r-conn" value={connId || defaultConn?.id || ""} onValueChange={(v) => { setConnId(v); setPlan(null); }} options={compatible.map((c) => ({ value: c.id, label: `${c.name} (${c.host || c.path}${c.database ? `/${c.database}` : ""})` }))} placeholder="Connect a target database first" /></Field>
                    {job?.resource_engine === "postgresql" && <Field label="Only these tables (optional)" htmlFor="r-tables" hint="schema.table, separated by commas. Indexes and constraints come back; foreign keys do not"><Input id="r-tables" value={tables} onChange={(e) => setTables(e.target.value)} placeholder="public.customers" /></Field>}
                  </>
                ) : (
                  <>
                    <Field label="Server" htmlFor="r-server"><SimpleSelect id="r-server" value={serverId || servers.data?.[0]?.id || ""} onValueChange={(v) => { setServerId(v); setPlan(null); }} options={(servers.data ?? []).map((s) => ({ value: s.id, label: `${s.name}${s.status === "ready" ? "" : " (offline)"}` }))} /></Field>
                    <Field label="Directory" htmlFor="r-dir" hint="Files land under this directory with their full original path."><Input id="r-dir" value={dir} onChange={(e) => { setDir(e.target.value); setPlan(null); }} /></Field>
                    <Field label="Only these files or folders (optional)" htmlFor="r-paths" hint="One per line, as in the file list of the backup, for example srv/app/uploads"><textarea id="r-paths" rows={2} value={paths} onChange={(e) => setPaths(e.target.value)} className="w-full rounded-lg bg-muted/60 px-3 py-2 text-[13px] outline-none ring-1 ring-border focus-visible:ring-2 focus-visible:ring-ring" /></Field>
                  </>
                )}
                {error && <p role="alert" className="text-[12.5px] font-medium text-danger" data-qa="restore-error">{error}</p>}
                {operator && <Button onClick={() => void preview()} disabled={actions.plan.isPending || !job || (isDb && compatible.length === 0)} data-qa="preview-restore">{actions.plan.isPending ? "Inspecting the target..." : "Preview the restore"}</Button>}
              </>
            )}
          </div>
        </Surface>
        <Surface>
          <SurfaceHeader title="3. Review and confirm" />
          <div className="px-5 pb-5 text-[13px]" data-qa="restore-plan">
            {!livePlan ? <p className="text-muted-foreground">The preview appears here. It asks the target&apos;s agent whether the target already holds data.</p> : (
              <div className="space-y-3">
                <dl className="grid grid-cols-[7rem_1fr] gap-y-1.5">
                  <dt className="text-muted-foreground">Backup</dt><dd className="font-medium">{String(livePlan.job)}, {formatDateTime(String(livePlan.run_finished_at))}</dd>
                  <dt className="text-muted-foreground">Restores into</dt><dd className="font-medium">{String(livePlan.target)}</dd>
                  <dt className="text-muted-foreground">Expected time</dt><dd className="font-medium">about {formatDuration(Number(livePlan.estimated_seconds) * 1000)}</dd>
                  <dt className="text-muted-foreground">Target</dt><dd className="font-medium">{livePlan.target_empty ? <span className="inline-flex items-center gap-1 text-savings"><CheckCircle2Icon className="size-4" />empty: nothing will be overwritten</span> : <span className="inline-flex items-center gap-1 text-warning"><AlertTriangleIcon className="size-4" />holds data</span>}</dd>
                </dl>
                {(livePlan.warnings as string[]).map((w) => <p key={w} className="rounded-lg bg-warning-soft px-3 py-2 text-warning">{w}</p>)}
                <p className="text-[12px] text-muted-foreground">{String(livePlan.note)}</p>
                {destructive && (
                  <div className="space-y-2 rounded-xl bg-danger-soft p-3">
                    <label className="flex items-center gap-2 font-medium text-danger"><Switch checked={overwrite} onCheckedChange={setOverwrite} aria-label="Overwrite the existing data" />Overwrite the existing data</label>
                    <Field label={`Type "${String(livePlan.confirm_phrase)}" to confirm`} htmlFor="r-typed"><Input id="r-typed" value={typed} onChange={(e) => setTyped(e.target.value)} autoComplete="off" /></Field>
                  </div>
                )}
                <Button variant={destructive ? "destructive" : "default"} onClick={() => void run()} disabled={actions.execute.isPending || (destructive && (!overwrite || typed.trim() !== String(livePlan.confirm_phrase)))} data-qa="confirm-restore">{actions.execute.isPending ? "Starting..." : destructive ? "Overwrite and restore" : "Restore"}</Button>
              </div>
            )}
          </div>
        </Surface>
      </div>
      <Surface className="mt-4">
        <SurfaceHeader title="Recent restores" />
        {!history.data || history.data.length === 0 ? <p className="px-5 pb-5 text-[13px] text-muted-foreground">No restores yet.</p> : (
          <Table>
            <TableHeader><TableRow><TableHead>When</TableHead><TableHead>Backup</TableHead><TableHead>Into</TableHead><TableHead>Result</TableHead></TableRow></TableHeader>
            <TableBody>
              {history.data.slice(0, 8).map((r: RestoreOut) => (
                <TableRow key={r.id} data-qa="restore-row" data-status={r.status}>
                  <TableCell className="text-[12.5px]">{formatDateTime(r.finished_at ?? r.created_at)}</TableCell>
                  <TableCell className="text-[12.5px]">{r.job_name}</TableCell>
                  <TableCell className="text-[12.5px]">{String((r.plan as Record<string, unknown>).target ?? "")}</TableCell>
                  <TableCell><RestoreStatusChip status={r.status} />{r.error && <div className="mt-1 max-w-sm truncate text-[12px] text-danger" title={r.error}>{r.error}</div>}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </Surface>
    </>
  );
}

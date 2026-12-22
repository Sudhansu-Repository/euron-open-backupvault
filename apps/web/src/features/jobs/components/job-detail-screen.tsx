"use client";

import { ArchiveRestoreIcon, ArrowLeftIcon, FlaskConicalIcon, PlayIcon, Trash2Icon } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import * as React from "react";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { ErrorState } from "@/components/error-state";
import { Hint } from "@/components/hint";
import { MetaList } from "@/components/meta-list";
import { PageHeader } from "@/components/page-header";
import { ScoreRing } from "@/components/score-ring";
import { LevelChip, TestStatusChip } from "@/components/status-chips";
import { Surface, SurfaceHeader } from "@/components/surface";
import { Button } from "@/components/ui/button";
import { Chip } from "@/components/ui/chip";
import { Skeleton } from "@/components/ui/skeleton";
import { Switch } from "@/components/ui/switch";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useCurrentOrg } from "@/features/orgs/api";
import { RunRow } from "@/features/runs/components/run-row";
import { useRuns } from "@/features/runs/api";
import { errorMessage } from "@/lib/api/errors";
import { clampPct, formatDateTime, formatDuration, formatRelative } from "@/lib/format";
import { can } from "@/lib/roles";
import { describeSchedule } from "@/lib/schedule";
import { KIND_LABEL } from "@/lib/status";

import { useJob, useJobActions, useRecoveryTests } from "../api";

const NEXT_STEP: Record<string, { text: string; href: string }> = {
  key: { text: "Export the recovery key and prove you hold it", href: "/security" },
  test: { text: "Run a recovery test now", href: "" },
  backup: { text: "Run a backup and let it verify", href: "" },
  redundancy: { text: "Add a second destination to this job", href: "/destinations" },
  path: { text: "Check the server and the destination", href: "/servers" },
};

export function JobDetailScreen({ id }: { id: string }) {
  const { role } = useCurrentOrg();
  const operator = can(role, "operator");
  const router = useRouter();
  const q = useJob(id);
  const runs = useRuns({ job_id: id }, 8);
  const tests = useRecoveryTests(id);
  const actions = useJobActions();
  const [removing, setRemoving] = React.useState(false);
  const [alsoBackups, setAlsoBackups] = React.useState(false);
  const j = q.data;

  if (q.isError) return <ErrorState error={q.error} onRetry={() => void q.refetch()} />;
  return (
    <>
      <Link href="/jobs" className="mb-3 inline-flex items-center gap-1 text-[12.5px] text-muted-foreground hover:text-foreground"><ArrowLeftIcon className="size-3.5" />All jobs</Link>
      <PageHeader
        title={j?.name ?? "Backup job"}
        description={j ? `${KIND_LABEL[j.kind]}: ${j.resource_name} on ${j.server_name}. ${describeSchedule(j.schedule)}.` : undefined}
        actions={
          j &&
          operator && (
            <>
              <Button variant="outline" size="sm" disabled={!!j.active_run_id || actions.runNow.isPending} onClick={() => actions.runNow.mutate(id, { onSuccess: () => toast.success("Backup started"), onError: (e) => toast.error(errorMessage(e)) })} data-qa="run-now"><PlayIcon />Back up now</Button>
              <Button variant="outline" size="sm" disabled={actions.recoveryTest.isPending} onClick={() => actions.recoveryTest.mutate(id, { onSuccess: () => toast.success("Recovery test started"), onError: (e) => toast.error(errorMessage(e)) })} data-qa="run-test"><FlaskConicalIcon />Test a restore</Button>
              <Button variant="outline" size="sm" render={<Link href={`/restore?job=${id}`} />}><ArchiveRestoreIcon />Restore</Button>
              <Button variant="subtle" size="icon-sm" aria-label="Delete this job" onClick={() => setRemoving(true)}><Trash2Icon /></Button>
            </>
          )
        }
      />
      <div className="space-y-4">
        <Surface>
          <SurfaceHeader title="Recovery readiness" titleExtra={<Hint term="readiness" />} description={j?.readiness.headline} />
          {!j ? <Skeleton className="m-5 h-40" /> : (
            <div className="grid gap-6 px-5 pb-5 md:grid-cols-[auto_1fr]" data-qa="readiness">
              <div className="flex flex-col items-center gap-2"><ScoreRing score={j.readiness.score} level={j.readiness.level} size={96} /><LevelChip level={j.readiness.level} /></div>
              <ul className="space-y-3">
                {j.readiness.components.map((c) => (
                  <li key={c.key} data-qa="readiness-component" data-key={c.key}>
                    <div className="flex items-baseline justify-between gap-3 text-[13px]"><span className="font-medium">{c.label}</span><span className="tabular text-muted-foreground">{c.points} / {c.max_points}</span></div>
                    <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-muted"><div className={c.ok ? "h-full bg-savings" : "h-full bg-warning"} style={{ width: `${clampPct(c.points, c.max_points)}%` }} /></div>
                    <div className="mt-1 flex flex-wrap items-center gap-x-2 text-[12px] text-muted-foreground">{c.detail}{c.ok === false && NEXT_STEP[c.key] && (NEXT_STEP[c.key]!.href ? <Link href={NEXT_STEP[c.key]!.href} className="font-medium text-primary hover:underline">{NEXT_STEP[c.key]!.text}</Link> : null)}</div>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </Surface>
        <Surface>
          <SurfaceHeader title="Setup" />
          <div className="px-5 pb-5">
            {!j ? <Skeleton className="h-12" /> : (
              <MetaList items={[
                { label: "Destinations", value: j.destinations.length },
                { label: "Key", value: `${j.key_name} v${j.key_version}` },
                { label: "Retention", value: j.policy_name ?? "keep all" },
                { label: "Mode", value: j.kind === "files" ? j.mode : "full dump" },
                { label: "Verification", value: j.verify_after ? "after every copy" : "off" },
                { label: "Recovery tests", value: j.recovery_test_every_days ? `every ${j.recovery_test_every_days} d` : "manual" },
              ]} />
            )}
            <div className="mt-3 flex flex-wrap gap-1.5">{j?.destinations.map((d) => <Chip key={d.id} tone={d.status === "error" ? "danger" : "neutral"}>{d.name} ({d.kind})</Chip>)}</div>
          </div>
        </Surface>
        <Surface>
          <SurfaceHeader title="Recovery tests" description="Real restores into a throwaway target, with checks." />
          {!tests.data ? <Skeleton className="m-5 h-12" /> : tests.data.length === 0 ? <p className="px-5 pb-5 text-[13px] text-muted-foreground">Never test-restored. Until a test passes, this job is never shown as recoverable.</p> : (
            <Table>
              <TableHeader><TableRow><TableHead>When</TableHead><TableHead>Result</TableHead><TableHead>Checks</TableHead><TableHead className="text-right">Took</TableHead></TableRow></TableHeader>
              <TableBody>
                {tests.data.slice(0, 5).map((t) => (
                  <TableRow key={t.id} data-qa="test-row" data-status={t.status}>
                    <TableCell className="text-[12.5px]">{formatDateTime(t.finished_at ?? t.created_at)}<div className="text-muted-foreground">{t.trigger}</div></TableCell>
                    <TableCell><TestStatusChip status={t.status} />{t.status === "passed" && t.strength === "loose" && <div className="mt-1 text-[11.5px] text-muted-foreground">row counts not compared</div>}</TableCell>
                    <TableCell className="text-[12.5px]">{t.error ? <span className="text-danger">{t.error}</span> : (t.checks as { name: string; ok: boolean; detail?: string }[]).map((c) => (<div key={c.name}><span className={c.ok ? "text-savings" : "text-danger"}>{c.ok ? "✓" : "✗"}</span> {c.name}<span className="text-muted-foreground">{c.detail ? `: ${c.detail}` : ""}</span></div>))}</TableCell>
                    <TableCell className="tabular text-right text-[12.5px]">{formatDuration(t.duration_ms)}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </Surface>
        <Surface>
          <SurfaceHeader title="Recent backups" action={<Link href={`/history?job=${id}`} className="text-[12.5px] text-primary hover:underline">All history</Link>} />
          {!runs.data ? <Skeleton className="m-5 h-24" /> : (
            <Table>
              <TableHeader><TableRow><TableHead>When</TableHead><TableHead>Result</TableHead><TableHead>Copies</TableHead><TableHead className="text-right">Size</TableHead><TableHead className="text-right">Took</TableHead></TableRow></TableHeader>
              <TableBody>{runs.data.pages.flatMap((p) => p.items).map((r) => <RunRow key={r.id} run={r} showJob={false} />)}</TableBody>
            </Table>
          )}
        </Surface>
        <p className="text-[12px] text-muted-foreground">{j?.last_run_at ? `Last run ${formatRelative(j.last_run_at)} (${formatDateTime(j.last_run_at)}).` : ""}</p>
      </div>
      <ConfirmDialog
        open={removing}
        onOpenChange={(o) => { setRemoving(o); if (!o) setAlsoBackups(false); }}
        title={`Delete ${j?.name ?? "this job"}?`}
        description="The job stops being scheduled and disappears from the dashboard. A job that still has stored backups is only deleted together with them, so no encrypted data is left behind at your destinations."
        confirmLabel={alsoBackups ? "Delete job and backups" : "Delete job"}
        pending={actions.remove.isPending}
        onConfirm={() => actions.remove.mutate({ id, deleteBackups: alsoBackups }, { onSuccess: () => { toast.success("Job deleted"); router.push("/jobs"); }, onError: (e) => toast.error(errorMessage(e)) })}
      >
        <label className="flex items-center gap-2 text-[13px]">
          <Switch checked={alsoBackups} aria-label="Also delete the stored backups" onCheckedChange={setAlsoBackups} />
          Also delete its stored backups from the destinations (protected backups block this)
        </label>
      </ConfirmDialog>
    </>
  );
}

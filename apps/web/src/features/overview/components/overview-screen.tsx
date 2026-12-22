"use client";

import {
  ArchiveRestoreIcon,
  ClockIcon,
  DatabaseIcon,
  HardDriveIcon,
  HistoryIcon,
  ServerIcon,
  ShieldCheckIcon,
  TriangleAlertIcon,
} from "lucide-react";
import Link from "next/link";
import { Bar, BarChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import { EmptyState } from "@/components/empty-state";
import { ErrorState } from "@/components/error-state";
import { Hint } from "@/components/hint";
import { PageHeader } from "@/components/page-header";
import { ScoreRing } from "@/components/score-ring";
import { LevelChip, RunStatusChip, TestStatusChip, RestoreStatusChip } from "@/components/status-chips";
import { Stat } from "@/components/stat";
import { Surface, SurfaceHeader } from "@/components/surface";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { useCurrentOrg } from "@/features/orgs/api";
import { formatBytes, formatDateTime, formatNumber, formatRelative } from "@/lib/format";
import { LEVEL } from "@/lib/status";

import { useOverview } from "../api";

const LEVELS = ["recoverable", "partial", "unproven", "at_risk", "unprotected"] as const;

export function OverviewScreen() {
  const { org } = useCurrentOrg();
  const q = useOverview();
  const o = q.data;
  return (
    <>
      <PageHeader
        title="Overview"
        description={org ? `${org.name}: what is protected, how recently, and whether it can really be restored.` : undefined}
        actions={
          <Button variant="outline" size="sm" render={<Link href="/restore" />}>
            <ArchiveRestoreIcon />
            Restore Center
          </Button>
        }
      />
      {q.isError && <ErrorState error={q.error} onRetry={() => void q.refetch()} />}
      {!q.isError && (
        <div className="space-y-4">
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-3 xl:grid-cols-6">
            <Stat label="Servers online" icon={ServerIcon} loading={!o} value={o ? `${o.servers_online} of ${o.servers_total}` : ""} tone={o && o.servers_online < o.servers_total ? "warn" : "default"} />
            <Stat label="Protected sources" icon={DatabaseIcon} loading={!o} value={o ? formatNumber(o.databases + o.file_sources) : ""} detail={o ? `${o.databases} ${o.databases === 1 ? "database" : "databases"}, ${o.file_sources} file ${o.file_sources === 1 ? "source" : "sources"}` : undefined} />
            <Stat label="Backups, 30 days" icon={ShieldCheckIcon} loading={!o} value={o ? formatNumber(o.backups_succeeded_30d) : ""} detail={o ? `${o.backups_failed_30d} failed` : undefined} tone={o && o.backups_failed_30d > 0 ? "warn" : "good"} />
            <Stat label="Stored (encrypted)" icon={HardDriveIcon} loading={!o} value={o ? formatBytes(o.storage_bytes) : ""} detail={o ? `${o.copies} copies` : undefined} />
            <Stat label="Last good backup" icon={HistoryIcon} loading={!o} value={o?.last_success ? formatRelative(o.last_success.at) : "None yet"} detail={o?.last_success?.job_name} />
            <Stat label="Next scheduled" icon={ClockIcon} loading={!o} value={o?.next_run ? formatRelative(o.next_run.at) : "None"} detail={o?.next_run?.job_name} />
          </div>

          <div className="grid grid-cols-1 gap-4 xl:grid-cols-[1.4fr_1fr]">
            <Surface>
              <SurfaceHeader
                title="Recovery readiness"
                titleExtra={<Hint term="readiness" />}
                description="Evidence, not a green light: a backup that was never test-restored is never shown as recoverable."
              />
              <div className="px-5 pb-5">
                {!o ? (
                  <Skeleton className="h-40" />
                ) : o.readiness.length === 0 ? (
                  <EmptyState
                    compact
                    icon={ShieldCheckIcon}
                    title="Nothing is protected yet"
                    description="Register a server, connect a database or a folder, and create a backup job. The readiness score appears as soon as there is a backup."
                    action={<Button size="sm" render={<Link href="/servers" />}>Register a server</Button>}
                  />
                ) : (
                  <>
                    <div className="mb-4 flex flex-wrap items-center gap-x-6 gap-y-2" data-qa="readiness-levels">
                      {o.readiness_average != null && <div className="tabular text-[13px] text-muted-foreground">Average <span className="text-[18px] font-semibold text-foreground">{o.readiness_average}</span> / 100</div>}
                      {LEVELS.filter((l) => (o.readiness_levels[l] ?? 0) > 0).map((l) => (
                        <div key={l} className="flex items-center gap-1.5 text-[13px]">
                          <LevelChip level={l} short />
                          <span className="tabular font-semibold">{o.readiness_levels[l]}</span>
                        </div>
                      ))}
                    </div>
                    <ul className="divide-y divide-hairline" data-qa="readiness-list">
                      {o.readiness.map((r) => (
                        <li key={r.job_id} className="flex items-center gap-3 py-2.5">
                          <ScoreRing score={r.score} level={r.level} size={44} />
                          <div className="min-w-0 flex-1">
                            <Link href={`/jobs/${r.job_id}`} className="block truncate text-[13.5px] font-medium hover:underline">{r.job_name}</Link>
                            <div className="truncate text-[12px] text-muted-foreground">{r.headline}</div>
                          </div>
                          <LevelChip level={r.level} short />
                        </li>
                      ))}
                    </ul>
                  </>
                )}
              </div>
            </Surface>

            <div className="space-y-4">
              <Surface>
                <SurfaceHeader title="Backups, last 14 days" />
                <div className="h-40 px-3 pb-3">
                  {!o ? (
                    <Skeleton className="h-full" />
                  ) : (
                    <ResponsiveContainer width="100%" height="100%">
                      <BarChart data={o.series.map((d) => ({ day: d.day.slice(5), Succeeded: d.succeeded, Failed: d.failed }))}>
                        <XAxis dataKey="day" tickLine={false} axisLine={false} fontSize={11} />
                        <YAxis allowDecimals={false} width={24} tickLine={false} axisLine={false} fontSize={11} />
                        <Tooltip cursor={{ fill: "var(--muted)" }} />
                        <Bar dataKey="Succeeded" stackId="a" fill="var(--savings)" isAnimationActive={false} radius={[3, 3, 0, 0]} />
                        <Bar dataKey="Failed" stackId="a" fill="var(--danger)" isAnimationActive={false} radius={[3, 3, 0, 0]} />
                      </BarChart>
                    </ResponsiveContainer>
                  )}
                </div>
              </Surface>
              <Surface>
                <SurfaceHeader title="Needs attention" />
                <div className="px-5 pb-4" data-qa="alerts">
                  {!o ? (
                    <Skeleton className="h-12" />
                  ) : o.alerts.length === 0 ? (
                    <p className="text-[13px] text-muted-foreground">Nothing needs attention.</p>
                  ) : (
                    <ul className="space-y-2.5">
                      {o.alerts.map((a, i) => (
                        <li key={i} className="flex items-start gap-2 text-[13px]">
                          <TriangleAlertIcon className="mt-0.5 size-4 shrink-0 text-warning" aria-hidden />
                          <div>
                            <div className="font-medium">{String(a.title)}</div>
                            <div className="text-muted-foreground">{String(a.detail)}</div>
                          </div>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              </Surface>
            </div>
          </div>

          <Surface>
            <SurfaceHeader title="Recent activity" />
            <div className="px-5 pb-4">
              {!o ? (
                <Skeleton className="h-24" />
              ) : o.activity.length === 0 ? (
                <p className="text-[13px] text-muted-foreground">No activity yet.</p>
              ) : (
                <ul className="divide-y divide-hairline" data-qa="activity">
                  {o.activity.map((a) => (
                    <li key={`${a.kind}-${a.ref_id}`} className="flex items-center gap-3 py-2.5 text-[13px]">
                      <span className="w-28 shrink-0 text-muted-foreground">{formatDateTime(a.at)}</span>
                      <span className="min-w-0 flex-1 truncate">{a.title}</span>
                      {a.kind === "backup" ? <RunStatusChip status={a.status} /> : a.kind === "restore" ? <RestoreStatusChip status={a.status} /> : <TestStatusChip status={a.status} />}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </Surface>
          <p className="sr-only">{Object.keys(LEVEL).join(", ")}</p>
        </div>
      )}
    </>
  );
}

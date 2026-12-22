"use client";

import { ErrorState } from "@/components/error-state";
import { PageHeader } from "@/components/page-header";
import { RoleNote } from "@/components/role-note";
import { Stat } from "@/components/stat";
import { Surface, SurfaceHeader } from "@/components/surface";
import { Chip } from "@/components/ui/chip";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { usePermissions } from "@/features/auth/api";
import { useSystem } from "@/features/settings/api";
import { formatNumber, formatRelative } from "@/lib/format";

export function SystemScreen() {
  const { instanceAdmin } = usePermissions();
  const q = useSystem();
  if (!instanceAdmin) {
    return (
      <>
        <PageHeader title="System" />
        <RoleNote>This page is for instance administrators.</RoleNote>
      </>
    );
  }
  const s = q.data;
  return (
    <>
      <PageHeader title="System" description="The installation itself: version, workers and what it holds." />
      {q.isError ? (
        <ErrorState error={q.error} onRetry={() => void q.refetch()} />
      ) : (
        <div className="space-y-4">
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <Stat label="Version" value={s?.version ?? ""} loading={!s} />
            <Stat label="Environment" value={s?.environment ?? ""} loading={!s} />
            <Stat label="Key sealing" value={s ? (s.key_mode === "kms" ? "KMS" : "Local") : ""} loading={!s} />
            <Stat label="Log storage" value={s ? (s.storage === "s3" ? "S3" : "Local") : ""} loading={!s} />
          </div>
          <Surface>
            <SurfaceHeader title="Workers" description="Each worker heartbeats on every loop." />
            {!s ? <Skeleton className="m-5 h-16" /> : (
              <Table>
                <TableHeader><TableRow><TableHead>Worker</TableHead><TableHead>Status</TableHead><TableHead>Seen</TableHead><TableHead>Runs</TableHead></TableRow></TableHeader>
                <TableBody>
                  {s.workers.map((w) => (
                    <TableRow key={w.name} data-qa="worker-row">
                      <TableCell className="font-mono text-[12px]">{w.name}</TableCell>
                      <TableCell><Chip tone={w.alive ? "success" : "danger"}>{w.alive ? "Alive" : "Silent"}</Chip></TableCell>
                      <TableCell className="text-[12.5px]">{formatRelative(w.last_seen_at)}</TableCell>
                      <TableCell className="tabular text-[12.5px]">{formatNumber(Number((w.stats as Record<string, unknown>).runs ?? 0))}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            )}
          </Surface>
          <Surface>
            <SurfaceHeader title="Everything it holds" />
            <dl className="grid grid-cols-2 gap-3 px-5 pb-5 sm:grid-cols-5">
              {Object.entries(s?.counts ?? {}).map(([k, v]) => (<div key={k}><dt className="text-[11.5px] font-medium text-muted-foreground capitalize">{k}</dt><dd className="tabular text-[18px] font-semibold">{formatNumber(v)}</dd></div>))}
            </dl>
          </Surface>
        </div>
      )}
    </>
  );
}

"use client";

import { ArchiveRestoreIcon, ArrowLeftIcon, DownloadIcon, ShieldCheckIcon, ShieldIcon, Trash2Icon } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import * as React from "react";
import { toast } from "sonner";

import { CodeBlock } from "@/components/code-block";
import { ConfirmDialog } from "@/components/confirm-dialog";
import { ErrorState } from "@/components/error-state";
import { Hint } from "@/components/hint";
import { MetaList } from "@/components/meta-list";
import { PageHeader } from "@/components/page-header";
import { ArtifactStatusChip, RunStatusChip } from "@/components/status-chips";
import { Surface, SurfaceHeader } from "@/components/surface";
import { Button } from "@/components/ui/button";
import { Chip } from "@/components/ui/chip";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useCurrentOrg } from "@/features/orgs/api";
import { errorMessage } from "@/lib/api/errors";
import { download } from "@/lib/api/client";
import { formatBytes, formatDateTime, formatDuration, formatRelative, formatNumber, shortSha } from "@/lib/format";
import { can } from "@/lib/roles";

import { useRun, useRunActions, useRunEntries } from "../api";

export function RunDetailScreen({ id }: { id: string }) {
  const { role } = useCurrentOrg();
  const operator = can(role, "operator");
  const router = useRouter();
  const q = useRun(id);
  const actions = useRunActions(id);
  const [removing, setRemoving] = React.useState(false);
  const [search, setSearch] = React.useState("");
  const r = q.data;
  const files = r?.job_kind === "files";
  const entries = useRunEntries(id, search, !!files);

  if (q.isError) return <ErrorState error={q.error} onRetry={() => void q.refetch()} />;
  const fp = (r?.fingerprint ?? null) as { version?: string; stable?: boolean; tables?: Record<string, number> } | null;
  return (
    <>
      <Link href="/history" className="mb-3 inline-flex items-center gap-1 text-[12.5px] text-muted-foreground hover:text-foreground"><ArrowLeftIcon className="size-3.5" />Backup history</Link>
      <PageHeader
        title={r ? `${r.job_name}, ${formatDateTime(r.finished_at ?? r.created_at)}` : "Backup run"}
        description={r?.error && r.status !== "succeeded" ? r.error : undefined}
        eyebrow={r && <RunStatusChip status={r.status} />}
        actions={r && operator && (
          <>
            {r.restorable && <Button size="sm" render={<Link href={`/restore?run=${r.id}&job=${r.job_id}`} />}><ArchiveRestoreIcon />Restore from this</Button>}
            <Button variant="outline" size="sm" disabled={actions.verify.isPending || !r.restorable} onClick={() => actions.verify.mutate(undefined, { onSuccess: () => toast.success("Verification queued"), onError: (e) => toast.error(errorMessage(e)) })} data-qa="verify-run"><ShieldCheckIcon />Verify copies</Button>
            <Button variant="outline" size="sm" disabled={actions.protect.isPending} onClick={() => actions.protect.mutate(!r.protected, { onError: (e) => toast.error(errorMessage(e)) })} data-qa="protect-run"><ShieldIcon />{r.protected ? "Unprotect" : "Protect"}</Button>
            <Button variant="subtle" size="icon-sm" aria-label="Delete this backup" onClick={() => setRemoving(true)}><Trash2Icon /></Button>
          </>
        )}
      />
      <div className="space-y-4">
        <Surface className="p-5">
          {!r ? <Skeleton className="h-12" /> : (
            <MetaList items={[
              { label: "Result", value: r.status },
              { label: "Trigger", value: `${r.trigger}${r.attempt > 1 ? `, attempt ${r.attempt}` : ""}` },
              { label: "Took", value: formatDuration(r.duration_ms) },
              { label: "Source size", value: r.source_bytes != null ? formatBytes(r.source_bytes) : "n/a" },
              { label: "Stored (encrypted)", value: r.stored_bytes != null ? formatBytes(r.stored_bytes) : "n/a" },
              { label: "Kept forever", value: r.protected ? "yes, protected" : "per retention", hint: <Hint term="protected" /> },
            ]} />
          )}
        </Surface>
        <Surface>
          <SurfaceHeader title="Stored copies" titleExtra={<Hint term="verified" />} description="Every copy is encrypted on the server before upload. Verify re-reads it and authenticates every chunk." />
          {!r ? <Skeleton className="m-5 h-16" /> : r.artifacts.length === 0 ? <p className="px-5 pb-5 text-[13px] text-muted-foreground">No copy was written.</p> : (
            <Table>
              <TableHeader><TableRow><TableHead>Destination</TableHead><TableHead>State</TableHead><TableHead className="text-right">Size</TableHead><TableHead>SHA-256</TableHead><TableHead>Verified</TableHead><TableHead className="w-24" /></TableRow></TableHeader>
              <TableBody>
                {r.artifacts.map((a) => (
                  <TableRow key={a.id} data-qa="artifact-row" data-status={a.status}>
                    <TableCell className="font-medium">{a.destination_name}<div className="text-[12px] font-normal text-muted-foreground">{a.destination_kind}</div></TableCell>
                    <TableCell><ArtifactStatusChip status={a.status} />{(a.error || a.verify_error) && <div className="mt-1 max-w-xs truncate text-[12px] text-danger" title={a.error ?? a.verify_error ?? ""}>{a.error ?? a.verify_error}</div>}</TableCell>
                    <TableCell className="tabular text-right text-[12.5px]">{a.size_bytes != null ? formatBytes(a.size_bytes) : "n/a"}</TableCell>
                    <TableCell className="font-mono text-[11.5px]" title={a.sha256 ?? ""}>{a.sha256 ? shortSha(a.sha256, 12) : "n/a"}</TableCell>
                    <TableCell className="text-[12.5px]">{a.verified_at ? formatRelative(a.verified_at) : "not yet"}</TableCell>
                    <TableCell>{operator && (a.status === "available" || a.status === "verified") && <Button variant="outline" size="xs" onClick={() => download(`/api/v1/artifacts/${a.id}/download`, `${a.id}.bva`).catch((e) => toast.error(errorMessage(e)))} data-qa="download"><DownloadIcon />Download</Button>}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </Surface>
        {fp?.tables && (
          <Surface>
            <SurfaceHeader title="What was backed up" titleExtra={<Hint term="fingerprint" />} description={`${fp.version ? `Server ${fp.version}. ` : ""}${fp.stable === false ? "The data changed while it was dumped, so a recovery test will not compare row counts." : "Row counts recorded at backup time."}`} />
            <div className="grid grid-cols-2 gap-x-6 gap-y-1 px-5 pb-5 text-[13px] sm:grid-cols-3 lg:grid-cols-4" data-qa="fingerprint">
              {Object.entries(fp.tables).map(([t, n]) => <div key={t} className="flex justify-between gap-2"><span className="truncate text-muted-foreground">{t}</span><span className="tabular font-medium">{formatNumber(n)}</span></div>)}
            </div>
          </Surface>
        )}
        {files && (
          <Surface>
            <SurfaceHeader title="Files in this backup" description={entries.data ? `${formatNumber(entries.data.total)} paths${entries.data.truncated ? " (showing the first 200)" : ""}. An incremental backup lists everything but stores only what changed.` : undefined} action={<Input aria-label="Search files" placeholder="Search paths" value={search} onChange={(e) => setSearch(e.target.value)} className="h-8 w-52" />} />
            <div className="max-h-80 overflow-auto px-5 pb-4" data-qa="entries">
              {!entries.data ? <Skeleton className="h-24" /> : entries.data.entries.map((e) => (
                <div key={e.path} className="flex items-center gap-2 py-1 font-mono text-[12px]"><span className="min-w-0 flex-1 truncate">{e.path}</span>{e.in_archive ? <Chip tone="info">stored</Chip> : <Chip>unchanged</Chip>}<span className="tabular w-16 text-right text-muted-foreground">{e.type === "file" ? formatBytes(e.size) : e.type}</span></div>
              ))}
            </div>
          </Surface>
        )}
        <Surface>
          <SurfaceHeader title="Run log" description="Secrets are replaced by [secret:NAME]." />
          <div className="px-5 pb-5">{!r ? <Skeleton className="h-24" /> : <CodeBlock value={r.log || "No log."} maxLines={12} />}</div>
        </Surface>
      </div>
      <ConfirmDialog
        open={removing}
        onOpenChange={setRemoving}
        title="Delete this backup?"
        description="Every stored copy is deleted through an agent. A protected backup, the only verified backup of a job, and a backup a later incremental builds on cannot be deleted."
        confirmLabel="Delete backup"
        pending={actions.remove.isPending}
        onConfirm={() => actions.remove.mutate(undefined, { onSuccess: () => { toast.success("Deletion queued"); router.push("/history"); }, onError: (e) => { toast.error(errorMessage(e)); setRemoving(false); } })}
      />
    </>
  );
}

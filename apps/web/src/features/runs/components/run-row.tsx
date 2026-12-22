import Link from "next/link";

import { ArtifactStatusChip, RunStatusChip } from "@/components/status-chips";
import { Chip } from "@/components/ui/chip";
import { TableCell, TableRow } from "@/components/ui/table";
import type { RunOut } from "@/lib/api/types";
import { formatBytes, formatDateTime, formatDuration } from "@/lib/format";

/** One backup run as a table row, shared by the history page and the job page. */
export function RunRow({ run, showJob = true }: { run: RunOut; showJob?: boolean }) {
  return (
    <TableRow data-qa="run-row" data-status={run.status}>
      <TableCell className="text-[12.5px]"><Link href={`/history/${run.id}`} className="font-medium hover:underline">{formatDateTime(run.finished_at ?? run.created_at)}</Link><div className="text-muted-foreground">{run.trigger}{run.attempt > 1 ? `, attempt ${run.attempt}` : ""}</div></TableCell>
      {showJob && <TableCell className="text-[13px]"><Link href={`/jobs/${run.job_id}`} className="hover:underline">{run.job_name}</Link></TableCell>}
      <TableCell><RunStatusChip status={run.status} />{run.error && run.status !== "succeeded" && <div className="mt-1 max-w-[18rem] truncate text-[12px] text-danger" title={run.error}>{run.error}</div>}</TableCell>
      <TableCell><div className="flex flex-wrap gap-1">{run.artifacts.map((a) => (<span key={a.id} title={`${a.destination_name}: ${a.status}`}><ArtifactStatusChip status={a.status} className="max-w-40" /></span>))}{run.artifacts.length === 0 && <span className="text-[12px] text-muted-foreground">none</span>}</div></TableCell>
      <TableCell className="tabular text-right text-[12.5px]">{run.stored_bytes != null ? formatBytes(run.stored_bytes) : "n/a"}{run.source_bytes != null && <div className="text-muted-foreground">from {formatBytes(run.source_bytes)}</div>}</TableCell>
      <TableCell className="tabular text-right text-[12.5px]">{formatDuration(run.duration_ms)}{run.protected && <div><Chip tone="info">protected</Chip></div>}</TableCell>
    </TableRow>
  );
}

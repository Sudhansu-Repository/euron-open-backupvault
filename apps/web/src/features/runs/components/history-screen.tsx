"use client";

import { HistoryIcon } from "lucide-react";
import { useSearchParams } from "next/navigation";
import * as React from "react";

import { EmptyState } from "@/components/empty-state";
import { ErrorState } from "@/components/error-state";
import { PageHeader } from "@/components/page-header";
import { Surface } from "@/components/surface";
import { TableSkeleton } from "@/components/table-skeleton";
import { Button } from "@/components/ui/button";
import { SimpleSelect } from "@/components/ui/select";
import { Table, TableBody, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useJobs } from "@/features/jobs/api";

import { useRuns } from "../api";
import { RunRow } from "./run-row";

const STATUS = [
  { value: "", label: "Any result" },
  { value: "succeeded", label: "Succeeded" },
  { value: "partial", label: "Partial" },
  { value: "failed", label: "Failed" },
  { value: "running", label: "Running" },
  { value: "queued", label: "Queued" },
];

export function HistoryScreen() {
  const params = useSearchParams();
  const [job, setJob] = React.useState(params.get("job") ?? "");
  const [status, setStatus] = React.useState("");
  const jobs = useJobs();
  const q = useRuns({ job_id: job, status });
  const rows = q.data?.pages.flatMap((p) => p.items) ?? [];
  return (
    <>
      <PageHeader
        title="Backup history"
        description="Every backup run with where its encrypted copies are and whether each was verified."
        actions={
          <>
            <SimpleSelect size="sm" className="w-48" aria-label="Job" value={job} onValueChange={setJob} options={[{ value: "", label: "All jobs" }, ...(jobs.data ?? []).map((j) => ({ value: j.id, label: j.name }))]} />
            <SimpleSelect size="sm" className="w-40" aria-label="Result" value={status} onValueChange={setStatus} options={STATUS} />
          </>
        }
      />
      <Surface>
        {q.isError ? (
          <ErrorState error={q.error} onRetry={() => void q.refetch()} />
        ) : !q.data ? (
          <TableSkeleton rows={6} cols={6} />
        ) : rows.length === 0 ? (
          <EmptyState icon={HistoryIcon} title="No backups yet" description="Runs appear here as soon as a job runs, with every copy and its verification state." />
        ) : (
          <>
            <Table>
              <TableHeader><TableRow><TableHead>When</TableHead><TableHead>Job</TableHead><TableHead>Result</TableHead><TableHead>Copies</TableHead><TableHead className="text-right">Size</TableHead><TableHead className="text-right">Took</TableHead></TableRow></TableHeader>
              <TableBody>{rows.map((r) => <RunRow key={r.id} run={r} />)}</TableBody>
            </Table>
            {q.hasNextPage && <div className="flex justify-center p-3"><Button variant="outline" size="sm" disabled={q.isFetchingNextPage} onClick={() => void q.fetchNextPage()}>{q.isFetchingNextPage ? "Loading..." : "Load more"}</Button></div>}
          </>
        )}
      </Surface>
    </>
  );
}

"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { useCurrentOrg } from "@/features/orgs/api";
import { api, unwrap } from "@/lib/api/client";
import type { JobOut, RecoveryTestOut, RunOut, Schedule } from "@/lib/api/types";
import { qk, STALE } from "@/lib/query-keys";

export function useJobs() {
  const { orgId } = useCurrentOrg();
  return useQuery({
    queryKey: qk.jobs(orgId),
    queryFn: (): Promise<JobOut[]> => unwrap(api.GET("/api/v1/jobs", { params: { query: { org_id: orgId } } })),
    enabled: !!orgId,
    staleTime: STALE.live,
    refetchInterval: (q) => (q.state.data?.some((j) => j.active_run_id) ? 3_000 : 15_000),
  });
}

export function useJob(id: string) {
  const { orgId } = useCurrentOrg();
  return useQuery({
    queryKey: qk.job(orgId, id),
    queryFn: (): Promise<JobOut> => unwrap(api.GET("/api/v1/jobs/{jid}", { params: { path: { jid: id } } })),
    enabled: !!orgId && !!id,
    staleTime: STALE.live,
    refetchInterval: (q) => (q.state.data?.active_run_id ? 3_000 : 15_000),
  });
}

export type JobInput = {
  name: string;
  connection_id: string | null;
  source_id: string | null;
  destination_ids: string[];
  key_id: string;
  policy_id: string | null;
  schedule: Schedule;
  enabled: boolean;
  mode: "full" | "incremental";
  full_every: number;
  verify_after: boolean;
  recovery_test_every_days: number | null;
};

export function useJobActions() {
  const client = useQueryClient();
  const { orgId } = useCurrentOrg();
  const refresh = () => {
    void client.invalidateQueries({ queryKey: qk.jobs(orgId) });
    void client.invalidateQueries({ queryKey: ["o", orgId, "job"] });
    void client.invalidateQueries({ queryKey: qk.overview(orgId) });
  };
  return {
    create: useMutation({ mutationFn: (body: JobInput) => unwrap(api.POST("/api/v1/jobs", { body: { org_id: orgId, ...body } })), onSuccess: refresh }),
    setEnabled: useMutation({
      mutationFn: ({ id, enabled }: { id: string; enabled: boolean }) => unwrap(api.PATCH("/api/v1/jobs/{jid}", { params: { path: { jid: id } }, body: { enabled } })),
      onSuccess: refresh,
    }),
    setSchedule: useMutation({
      mutationFn: ({ id, schedule }: { id: string; schedule: Schedule }) => unwrap(api.PATCH("/api/v1/jobs/{jid}", { params: { path: { jid: id } }, body: { schedule } })),
      onSuccess: refresh,
    }),
    remove: useMutation({
      mutationFn: ({ id, deleteBackups }: { id: string; deleteBackups: boolean }) =>
        unwrap(api.DELETE("/api/v1/jobs/{jid}", { params: { path: { jid: id }, query: { delete_backups: deleteBackups } } })),
      onSuccess: refresh,
    }),
    runNow: useMutation({
      mutationFn: (id: string): Promise<RunOut> => unwrap(api.POST("/api/v1/jobs/{jid}/run", { params: { path: { jid: id } } })),
      onSuccess: () => {
        refresh();
        void client.invalidateQueries({ queryKey: ["o", orgId, "runs"] });
      },
    }),
    recoveryTest: useMutation({
      mutationFn: (id: string): Promise<RecoveryTestOut> => unwrap(api.POST("/api/v1/jobs/{jid}/recovery-test", { params: { path: { jid: id } } })),
      onSuccess: () => {
        refresh();
        void client.invalidateQueries({ queryKey: ["o", orgId, "recovery-tests"] });
      },
    }),
  };
}

export function useRecoveryTests(jobId?: string) {
  const { orgId } = useCurrentOrg();
  return useQuery({
    queryKey: qk.tests(orgId, jobId),
    queryFn: (): Promise<RecoveryTestOut[]> => unwrap(api.GET("/api/v1/recovery-tests", { params: { query: { org_id: orgId, job_id: jobId } } })),
    enabled: !!orgId,
    staleTime: STALE.live,
    refetchInterval: (q) => (q.state.data?.some((t) => t.status === "queued" || t.status === "running") ? 3_000 : 20_000),
  });
}

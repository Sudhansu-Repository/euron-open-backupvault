"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { useCurrentOrg } from "@/features/orgs/api";
import { api, unwrap } from "@/lib/api/client";
import type { RestoreOut } from "@/lib/api/types";
import { qk, STALE } from "@/lib/query-keys";

export function useRestores() {
  const { orgId } = useCurrentOrg();
  return useQuery({
    queryKey: qk.restores(orgId),
    queryFn: (): Promise<RestoreOut[]> => unwrap(api.GET("/api/v1/restores", { params: { query: { org_id: orgId } } })),
    enabled: !!orgId,
    staleTime: STALE.live,
    refetchInterval: (q) => (q.state.data?.some((r) => r.status === "queued" || r.status === "running") ? 2_000 : 20_000),
  });
}

export type PlanInput = {
  run_id: string | null;
  job_id: string | null;
  at: string | null;
  target: { server_id?: string; connection_id?: string; path?: string };
  tables: string[];
  paths: string[];
};

export function useRestoreActions() {
  const client = useQueryClient();
  const { orgId } = useCurrentOrg();
  const refresh = () => void client.invalidateQueries({ queryKey: qk.restores(orgId) });
  return {
    plan: useMutation({ mutationFn: (body: PlanInput) => unwrap(api.POST("/api/v1/restores/plan", { body: { org_id: orgId, ...body } })), onSuccess: refresh }),
    execute: useMutation({
      mutationFn: ({ id, plan_hash, overwrite, confirm_text }: { id: string; plan_hash: string; overwrite: boolean; confirm_text: string }) =>
        unwrap(api.POST("/api/v1/restores/{rid}/execute", { params: { path: { rid: id } }, body: { plan_hash, overwrite, confirm_text } })),
      onSuccess: refresh,
    }),
  };
}
